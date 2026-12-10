"""Pipeline entry: python pipeline/run.py <season-start-year>   e.g. 2026 -> 2026-27"""
import os, sys, datetime as dt
sys.path.insert(0, os.path.dirname(__file__))
import fetch, compute
from nhl_api import ROOT, log_calls
y = int(sys.argv[1]); season = int(f"{y}{y+1}")
print(f"NHL refresh for {season}")
games = fetch.schedule(season, dt.date.today())
print(f"  schedule: {len(games)} games, {sum(g['state'] in fetch.FINAL for g in games)} final")
fetch.pbp(season, games)
goalies = fetch.goalies(season)
try:
    skaters = fetch.skaters(season)
except Exception as e:
    print(f"  skater names unavailable ({e}); box scores will show player numbers"); skaters = []
odds = fetch.odds(season)
log_calls()
compute.run(season, games, goalies, os.path.join(ROOT, "site", "data", "nhl.json"), odds)
try:   # box scores fail soft: the matchup data above is already written
    compute.box_run(season, games, goalies, skaters, os.path.join(ROOT, "site", "data", "box.json"))
except Exception as e:
    print(f"  box scores failed ({e}); keeping the last published box.json")
