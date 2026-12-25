from collections import Counter
import csv
from datetime import datetime, timezone
import os
import re
import requests
import statistics

TOP_N = 300
DATA_DIR = "data"
ROLIMONS_URL = "https://api.rolimons.com/games/v1/gamelist"
HEADERS = {"User-Agent": "roblox-top300-tracker/1.0"}

STOP_WORDS = {
    "the", "and", "for", "with", "you", "your", "new", "update", "upd",
    "beta", "alpha", "free", "from", "into", "this", "that", "more", "all",
    "out", "now", "event", "mega", "super", "roblox", "game", "games", "play",
}


def chunks(items, size):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def get_top_games_from_rolimons(top_n):
    resp = requests.get(ROLIMONS_URL, timeout=25, headers=HEADERS)
    resp.raise_for_status()
    payload = resp.json()
    if not payload.get("success"):
        raise RuntimeError("Rolimons API returned success=False")

    games = []
    for place_id, info in payload.get("games", {}).items():
        if isinstance(info, list) and len(info) >= 2 and isinstance(info[1], int):
            games.append((int(place_id), info))

    games.sort(key=lambda x: x[1][1], reverse=True)
    return games[:top_n]


def resolve_universe_ids(place_ids):
    mapping = {}
    for pid in place_ids:
        try:
            r = requests.get(
                f"https://apis.roblox.com/universes/v1/places/{pid}/universe",
                timeout=10,
                headers=HEADERS,
            )
            if r.status_code == 200:
                uid = r.json().get("universeId")
                if uid:
                    mapping[pid] = uid
        except Exception:
            continue
    return mapping


def fetch_roblox_details(universe_ids):
    details = {}
    for batch in chunks(list(set(universe_ids)), 100):
        ids_str = ",".join(str(u) for u in batch)
        try:
            r = requests.get(
                "https://games.roblox.com/v1/games",
                params={"universeIds": ids_str},
                timeout=20,
                headers=HEADERS,
            )
            if r.status_code == 200:
                for g in r.json().get("data", []):
                    details[g["id"]] = g
        except Exception:
            pass
    return details


def fetch_roblox_votes(universe_ids):
    votes = {}
    for batch in chunks(list(set(universe_ids)), 100):
        ids_str = ",".join(str(u) for u in batch)
        try:
            r = requests.get(
                "https://games.roblox.com/v1/games/votes",
                params={"universeIds": ids_str},
                timeout=20,
                headers=HEADERS,
            )
            if r.status_code == 200:
                for v in r.json().get("data", []):
                    votes[v["id"]] = v
        except Exception:
            pass
    return votes


def extract_words(title):
    words = re.findall(r"[a-zA-Z]{3,}", title.lower())
    return {w for w in words if w not in STOP_WORDS}


def clean_cell(text, max_len=28):
    cleaned = str(text or "—").replace("|", "/").replace("\n", " ").strip()
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1] + "…"
    return cleaned


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    date_str = now_dt.strftime("%Y-%m-%d")
    time_label = now_dt.strftime("%Y-%m-%d %H:%M UTC")

    games_file = os.path.join(DATA_DIR, f"games_{date_str}.csv")
    overview_file = os.path.join(DATA_DIR, "overview_latest.md")

    top_games = get_top_games_from_rolimons(TOP_N)
    place_ids = [g[0] for g in top_games]

    place_to_universe = resolve_universe_ids(place_ids)
    universe_ids = list(place_to_universe.values())

    details_map = fetch_roblox_details(universe_ids)
    votes_map = fetch_roblox_votes(universe_ids)

    total = len(top_games)
    genre_counts = Counter()
    word_counts = Counter()
    records = []

    games_exists = os.path.exists(games_file)
    with open(games_file, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not games_exists:
            writer.writerow([
                "timestamp_utc", "rank", "place_id", "universe_id", "name",
                "active_players", "visits", "favorites", "up_votes", "down_votes",
                "like_percent", "genre", "genre_l1", "genre_l2",
                "creator_id", "creator_name", "creator_type", "creator_verified",
                "price_robux", "max_players", "copying_allowed",
                "created_utc", "updated_utc", "rolimons_raw",
            ])

        for rank, (pid, r_info) in enumerate(top_games, start=1):
            r_name = str(r_info[0])
            r_players = int(r_info[1])
            uid = place_to_universe.get(pid)
            d = details_map.get(uid, {}) if uid else {}
            v = votes_map.get(uid, {}) if uid else {}

            name = d.get("name") or r_name
            playing = d.get("playing") if d.get("playing") is not None else r_players
            visits = d.get("visits", "")
            favs = d.get("favoritedCount", "")
            up = v.get("upVotes", "") if v else ""
            down = v.get("downVotes", "") if v else ""
            like_pct = (
                round((up / (up + down)) * 100, 1)
                if isinstance(up, int) and isinstance(down, int) and (up + down) > 0
                else ""
            )
            genre = d.get("genre") or "Unknown"
            genre_l1 = d.get("genre_l1", "")
            genre_l2 = d.get("genre_l2", "")
            creator = d.get("creator", {}) or {}
            creator_id = creator.get("id", "")
            creator_name = creator.get("name", "")
            creator_type = creator.get("type", "")
            creator_verified = creator.get("hasVerifiedBadge", "")
            price = d.get("price") if d.get("price") is not None else 0
            max_players = d.get("maxPlayers", "")
            copying_allowed = d.get("copyingAllowed", "")
            created = d.get("created", "")
            updated = d.get("updated", "")

            writer.writerow([
                now_iso, rank, pid, uid or "", name,
                playing, visits, favs, up, down,
                like_pct, genre, genre_l1, genre_l2,
                creator_id, creator_name, creator_type, creator_verified,
                price, max_players, copying_allowed,
                created, updated, str(r_info),
            ])

            records.append({
                "rank": rank,
                "name": name,
                "playing": playing,
                "genre": genre,
                "creator_name": creator_name,
            })

            genre_counts[genre] += 1
            for w in extract_words(name):
                word_counts[w] += 1

    player_counts = [r["playing"] for r in records]
    total_players = sum(player_counts)
    avg_players = round(total_players / total) if total else 0
    median_players = round(statistics.median(player_counts)) if player_counts else 0
    top_game = records[0] if records else {"name": "—", "playing": 0}

    lines = [
        "# Top 300 Roblox Games Overview",
        f"**Last Updated:** `{time_label}`",
        "",
        "| Metric | Value |",
        "| :--- | ---: |",
        f"| Total Active Players (Top {total}) | {total_players:,} |",
        f"| Average Players per Game | {avg_players:,} |",
        f"| Median Players per Game | {median_players:,} |",
        f"| #1 Game | {clean_cell(top_game['name'], 32)} ({top_game['playing']:,}) |",
        "",
        "## Genre Breakdown & Top Title Keywords",
        "| Genre | Games | % | Keyword | Games | % |",
        "| :--- | ---: | ---: | :--- | ---: | ---: |",
    ]

    top_genres = genre_counts.most_common(12)
    top_words = word_counts.most_common(12)
    rows_count = max(len(top_genres), len(top_words))
    for i in range(rows_count):
        if i < len(top_genres):
            g, gc = top_genres[i]
            g_pct = f"{(gc / total) * 100:.1f}%"
            g_cols = f"| {clean_cell(g, 18)} | {gc} | {g_pct} "
        else:
            g_cols = "| | | "

        if i < len(top_words):
            w, wc = top_words[i]
            w_pct = f"{(wc / total) * 100:.1f}%"
            w_cols = f"| {w} | {wc} | {w_pct} |"
        else:
            w_cols = "| | | |"

        lines.append(g_cols + w_cols)

    lines.extend([
        "",
        "## Top 300 Games (Two-Column Table)",
        "| # | Game | Players | Genre | # | Game | Players | Genre |",
        "| ---: | :--- | ---: | :--- | ---: | :--- | ---: | :--- |",
    ])

    for i in range(0, len(records), 2):
        left = records[i]
        l_str = (
            f"| **{left['rank']}** | {clean_cell(left['name'])} "
            f"| {left['playing']:,} | {clean_cell(left['genre'], 14)} "
        )
        if i + 1 < len(records):
            right = records[i + 1]
            r_str = (
                f"| **{right['rank']}** | {clean_cell(right['name'])} "
                f"| {right['playing']:,} | {clean_cell(right['genre'], 14)} |"
            )
        else:
            r_str = "| | | | |"

        lines.append(l_str + r_str)

    md_text = "\n".join(lines) + "\n"
    with open(overview_file, "w", encoding="utf-8") as f:
        f.write(md_text)

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as f:
            f.write(md_text)

    print(f"Saved {total} games and clean overview at {now_iso}")


if __name__ == "__main__":
    main()
