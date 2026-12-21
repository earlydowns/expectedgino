"""Builds pipeline/coach_games_hist.csv: one row per team-game, 2017-18 to 2025-26, from cache/history
(play-by-play and coaches; run coach_backfill.py first). The daily pipeline adds the current season to it.
Run: python scripts/research/build_coach_history.py"""
import os, sys, json, datetime as dt
import pandas as pd
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import nhl_api, fetch, compute
HIST = os.path.join(ROOT, "cache", "history"); nhl_api.CACHE = HIST; fetch.CACHE = HIST; compute.CACHE = HIST
rows = []
for s in [20172018, 20182019, 20192020, 20202021, 20212022, 20222023, 20232024, 20242025, 20252026]:
    games = fetch.schedule(s, dt.date(int(str(s)[4:]), 7, 1))
    C = json.load(open(os.path.join(HIST, "coaches", f"{s}.json")))
    df, _, _ = compute.parse(compute.load_games(s)); df = compute.add_xg(df)
    r = compute.coach_games(s, df, games, C); rows += r; print(s, len(r), flush=True)
pd.DataFrame(rows).to_csv(os.path.join(ROOT, "pipeline", "coach_games_hist.csv"), index=False)
print("rows", len(rows))
