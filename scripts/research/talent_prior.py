"""Track records behind the talent-adjusted xG: each goalie's and shooter's expected goals and goals over the
two most recent completed seasons (shots at a goalie; empty net excluded). compute.talent() adds this season's
shots and shrinks toward average: goalies by 3,000 shots, shooters by 500 (chosen in the 2021-22 to 2025-26
backtest; see README). Run each summer with the two latest seasons:
    python scripts/research/talent_prior.py 20242025 20252026
Writes pipeline/talent_prior.json (needs cache/history).
"""
import os, sys, json
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import nhl_api, compute
import pandas as pd
HIST = os.path.join(ROOT, "cache", "history"); compute.CACHE = HIST; nhl_api.CACHE = HIST
SEASONS = [int(s) for s in sys.argv[1:]] or [20242025, 20252026]
G, F = [], []
for s in SEASONS:
    df, _, _ = compute.parse(compute.load_games(s)); df = compute.add_xg(df)
    ne = df[df.ev.isin(compute.UNB) & (df.opp_g == 1)]
    G.append(ne[ne.goalie.notna()][["goalie", "xg", "goal"]]); F.append(ne[ne.shooter.notna()][["shooter", "xg", "goal"]])
g = pd.concat(G).groupby("goalie").agg(x=("xg", "sum"), g=("goal", "sum"), n=("xg", "size"))
f = pd.concat(F).groupby("shooter").agg(x=("xg", "sum"), g=("goal", "sum"), n=("xg", "size"))
pack = lambda d: {str(int(k)): [round(float(r.x), 2), int(r.g), int(r.n)] for k, r in d.iterrows()}
json.dump(dict(seasons=SEASONS, KG=3000, KF=500, goalies=pack(g), shooters=pack(f)),
          open(os.path.join(ROOT, "pipeline", "talent_prior.json"), "w"), separators=(",", ":"))
print(f"wrote pipeline/talent_prior.json: {len(g)} goalies, {len(f)} shooters")
