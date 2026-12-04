"""Build the historical reference table behind the radar's default scale.

For each of the last three completed seasons, re-run the site's own metrics on every
game played up to the date when the median team had played N games (N = 10, 12, ... 82).
Goalies: goals saved above expected per 100 unblocked shots, for every goalie with 5+ games by then.
The result is, for each checkpoint and spoke, the sorted values of all 96 team-seasons
at that same point of the season. compute.py places this season's teams in that
distribution, so a spoke means the same thing in December as in April and in any year.

Needs cache/history (local only). Run each summer after a season ends, moving the window:
    python scripts/research/hist_reference.py 20232024 20242025 20252026
Writes pipeline/hist_ref.json.
"""
import os, sys, json
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import nhl_api, compute
HIST = os.path.join(ROOT, "cache", "history"); compute.CACHE = HIST; nhl_api.CACHE = HIST

SEASONS = [int(s) for s in sys.argv[1:]] or [20232024, 20242025, 20252026]
CKPTS = list(range(10, 83, 2))   # before ~10 games every team has home and road games; earlier dates use 10
SIDES = ("o", "d", "oa", "da")
ref = {str(n): {s: {} for s in SIDES} for n in CKPTS}
for n in CKPTS: ref[str(n)]["g"] = []   # goalie GSAx per 100 unblocked shots, goalies with 5+ games

for season in SEASONS:
    df, toi, pens = compute.parse(compute.load_games(season)); df = compute.add_xg(df)
    gd = df.groupby("game").date.first()
    gm = toi[["game", "home", "away"]].drop_duplicates()
    gm = gm.assign(date=gm.game.map(gd)).dropna().sort_values(["date", "game"])
    # games played by each team after each date
    dates = sorted(gm.date.unique()); cnt = {}; med_by_date = {}
    for d in dates:
        for _, r in gm[gm.date == d].iterrows():
            cnt[r.home] = cnt.get(r.home, 0) + 1; cnt[r.away] = cnt.get(r.away, 0) + 1
        med_by_date[d] = float(np.median(list(cnt.values()))) if len(cnt) == 32 else 0
    for n in CKPTS:
        cut = next((d for d in dates if med_by_date[d] >= n), dates[-1])
        games = set(gm[gm.date <= cut].game)
        T, _ = compute.metrics(df[df.game.isin(games)], toi[toi.game.isin(games)], pens[pens.game.isin(games)], [])
        for s in SIDES:
            for k, v in next(iter(T.values()))[s].items():
                ref[str(n)][s].setdefault(k, []).extend(round(T[t][s][k], 3) for t in T)
        ref[str(n)]["g"].extend(compute.goalie_per_shot(df[df.game.isin(games)])["g100"].round(3).tolist())
    print(f"{season}: done")

for n in ref:
    for s in SIDES:
        for k in ref[n][s]: ref[n][s][k] = sorted(ref[n][s][k])
    ref[n]["g"] = sorted(ref[n]["g"])
out = dict(seasons=SEASONS, checkpoints=CKPTS, ref=ref)
json.dump(out, open(os.path.join(ROOT, "pipeline", "hist_ref.json"), "w"), separators=(",", ":"))
print("wrote pipeline/hist_ref.json")
