"""Pull the season schedule and play-by-play for every finished game.
Past schedule weeks and finished games are cached forever under cache/."""
import datetime as dt, json, os
from nhl_api import cached, CACHE, WEB, STATS, CALLS, log_calls, _read, _write, _http_json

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
    end = (today + dt.timedelta(days=17)).isoformat()   # far enough for each team's next 5
    while date and date <= end and date not in seen:
        seen.add(date)
        wk_end = (dt.date.fromisoformat(date) + dt.timedelta(days=6))
        path = os.path.join(CACHE, "schedule", str(season), f"{date}.json")
        wk = None
        if os.path.exists(path):
            wk = _read(path)
            if isinstance(wk, dict) and "_fetched" in wk: wk = wk["data"]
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
                                  "start": g.get("startTimeUTC"), "as": g["awayTeam"].get("score"),
                                  "hs": g["homeTeam"].get("score"), "lpt": (g.get("gameOutcome") or {}).get("lastPeriodType")})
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

def skaters(season):
    """Skater names for box scores (one call for the whole league)."""
    out, start, total = [], 0, 1
    while start < total:   # the stats API caps skater pages at 100 rows
        url = f"{STATS}/skater/summary?start={start}&limit=100&cayenneExp=seasonId={season}%20and%20gameTypeId=2"
        d = cached(url, os.path.join(CACHE, "skaters", str(season), f"{start}.json"), max_age=12 * 3600)
        out += d["data"]; total = d.get("total", 0); start += 100
        if not d["data"]: break
    return out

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

def odds(season):
    """Pre-game lines from the NHL's partner feed (DraftKings in the US). The feed only covers
    the current day and turns into live prices once a game starts, so each run saves a snapshot
    per game while it is still pre-game, and the last pre-game snapshot is kept forever."""
    import time as _t, datetime as _dt
    folder = os.path.join(CACHE, "odds", str(season))
    try:
        d = _http_json(f"{WEB}/partner-game/US/now")
        now = _dt.datetime.now(_dt.timezone.utc)
        partner = (d.get("bettingPartner") or {}).get("name", "")
        n = 0
        for g in d.get("games", []):
            start = _dt.datetime.fromisoformat(g["startTimeUTC"].replace("Z", "+00:00"))
            if g.get("gameType") != 2 or start <= now:
                continue  # never overwrite a pre-game line with live prices
            snap = {"id": g["gameId"], "partner": partner, "fetched": now.isoformat(timespec="minutes"),
                    "away": g["awayTeam"]["abbrev"], "home": g["homeTeam"]["abbrev"],
                    "awayOdds": g["awayTeam"].get("odds", []), "homeOdds": g["homeTeam"].get("odds", [])}
            _write(os.path.join(folder, f"{g['gameId']}.json"), snap); n += 1
        print(f"  odds: {n} pre-game lines saved ({partner})")
    except Exception as e:
        print(f"  odds failed; continuing with saved lines ({e})")
    out = {}
    if os.path.isdir(folder):
        for fn in os.listdir(folder):
            if fn.endswith(".json"):
                o = _read(os.path.join(folder, fn)); out[o["id"]] = o
    return out


def coaches(season, games):
    """Head coach of each side for every finished game: {game id: [away coach, home coach]}, kept in
    cache/coaches/<season>.json and filled in as games finish (one call per game, once)."""
    path = os.path.join(CACHE, "coaches", f"{season}.json")
    C = json.load(open(path)) if os.path.exists(path) else {}
    n = 0
    for g in games:
        if g["state"] not in FINAL or str(g["id"]) in C: continue
        try:
            gi = _http_json(f"{WEB}/gamecenter/{g['id']}/right-rail").get("gameInfo", {})
        except Exception as e:
            print(f"  coach lookup failed for {g['id']}: {e}"); continue
        C[str(g["id"])] = [(gi.get("awayTeam", {}).get("headCoach") or {}).get("default"), (gi.get("homeTeam", {}).get("headCoach") or {}).get("default")]
        n += 1
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(C, open(path, "w"), separators=(",", ":"))
    print(f"  coaches: {n} new games")
    return C
