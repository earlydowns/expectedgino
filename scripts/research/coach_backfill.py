"""One-time: play-by-play for 2017-18 and 2018-19 into cache/history, and the head coaches of every regular-season
game 2017-18 to 2025-26 into cache/history/coaches/<season>.json ({game id: [away coach, home coach]}).
Run: python scripts/research/coach_backfill.py"""
import os, sys, json, datetime as dt, time
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import nhl_api, fetch, compute
HIST = os.path.join(ROOT, "cache", "history"); nhl_api.CACHE = HIST; fetch.CACHE = HIST; compute.CACHE = HIST
SEASONS = [20172018, 20182019, 20192020, 20202021, 20212022, 20222023, 20232024, 20242025, 20252026]
for s in SEASONS:
    games = fetch.schedule(s, dt.date(int(str(s)[4:]), 7, 1))
    if s < 20192020: fetch.pbp(s, games)
    out = os.path.join(HIST, "coaches", f"{s}.json"); os.makedirs(os.path.dirname(out), exist_ok=True)
    C = json.load(open(out)) if os.path.exists(out) else {}
    todo = [g for g in games if g["state"] in ("OFF", "FINAL") and str(g["id"]) not in C and g["id"] % 1000000 < 30000]
    for i, g in enumerate(todo):
        try:
            gi = nhl_api._http_json(f"https://api-web.nhle.com/v1/gamecenter/{g['id']}/right-rail").get("gameInfo", {})
            C[str(g["id"])] = [(gi.get("awayTeam", {}).get("headCoach") or {}).get("default"), (gi.get("homeTeam", {}).get("headCoach") or {}).get("default")]
        except Exception as e:
            print("fail", g["id"], e, flush=True)
        if i % 200 == 0:
            json.dump(C, open(out, "w")); print(s, i, len(todo), flush=True)
    json.dump(C, open(out, "w")); print(s, "coaches", len(C), flush=True)
