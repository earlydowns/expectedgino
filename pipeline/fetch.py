"""Pull the season schedule and play-by-play for every finished game.
Past schedule weeks and finished games are cached forever under cache/."""
import datetime as dt, os
from nhl_api import cached, CACHE, WEB, STATS, CALLS, log_calls, _read

FINAL = {"OFF", "FINAL"}
KEEP = {"shot-on-goal", "goal", "missed-shot", "blocked-shot", "faceoff", "hit", "giveaway",
        "takeaway", "penalty", "stoppage", "period-start", "period-end"}

def compact(d):
    return {"id": d["id"], "season": d["season"], "date": d["gameDate"],
            "home": d["homeTeam"]["abbrev"], "away": d["awayTeam"]["abbrev"],
            "homeId": d["homeTeam"]["id"], "awayId": d["awayTeam"]["id"], "state": d.get("gameState"),
            "roster": [[r["playerId"], r["teamId"], r["positionCode"]] for r in d.get("rosterSpots", [])],
            "plays": [{"e": p["typeDescKey"], "per": p["periodDescriptor"]["number"],
                       "ptype": p["periodDescriptor"].get("periodType"), "t": p.get("timeInPeriod"),
                       "sit": p.get("situationCode"), "hds": p.get("homeTeamDefendingSide"),
                       "d": p.get("details", {})} for p in d["plays"] if p["typeDescKey"] in KEEP]}

def schedule(season, today):
    """All regular-season games of the season, walking week by week."""
    start = f"{str(season)[:4]}-09-20"
    games, date, seen = [], start, set()
    end = (today + dt.timedelta(days=10)).isoformat()
    while date and date <= end and date not in seen:
        seen.add(date)
        wk_end = (dt.date.fromisoformat(date) + dt.timedelta(days=6))
        path = os.path.join(CACHE, "schedule", str(season), f"{date}.json")
        wk = None
        if os.path.exists(path):
            wk = _read(path)
            finished = wk_end < today and all(g.get("gameState") in FINAL for w in wk.get("gameWeek", [])
                                              for g in w["games"] if g.get("gameType") == 2)
            if not finished:
                wk = cached(f"{WEB}/schedule/{date}", path, max_age=3 * 3600)
            else:
                CALLS["cache_hits"] += 1
        else:
            wk = cached(f"{WEB}/schedule/{date}", path, max_age=3 * 3600)
        for w in wk.get("gameWeek", []):
            for g in w["games"]:
                if g.get("gameType") == 2 and g["season"] == season:
                    games.append({"id": g["id"], "date": w["date"], "away": g["awayTeam"]["abbrev"],
                                  "home": g["homeTeam"]["abbrev"], "state": g.get("gameState"),
                                  "start": g.get("startTimeUTC")})
        date = wk.get("nextStartDate")
    return games

def pbp(season, games):
    n_new = 0
    for g in games:
        if g["state"] not in FINAL:
            continue
        path = os.path.join(CACHE, "pbp", str(season), f"{g['id']}.json.gz")
        if not os.path.exists(path):
            n_new += 1
        cached(f"{WEB}/gamecenter/{g['id']}/play-by-play", path, max_age=None,
               transform=compact, keep_if=lambda o: o.get("state") in FINAL)
    print(f"  play-by-play: {n_new} newly finished games pulled")

def goalies(season):
    url = f"{STATS}/goalie/summary?limit=-1&cayenneExp=seasonId={season}%20and%20gameTypeId=2"
    return cached(url, os.path.join(CACHE, "goalies", f"{season}.json"), max_age=3 * 3600)["data"]

if __name__ == "__main__":
    import sys
    season = int(sys.argv[1])
    today = dt.date.today()
    g = schedule(season, today)
    print(f"  schedule: {len(g)} games, {sum(x['state'] in FINAL for x in g)} final")
    pbp(season, g)
    goalies(season)
    log_calls()
