"""Which first-N-games stat best predicts rest-of-season goal differential per game?
Empty-net shots/goals excluded. Out-of-sample R2 via leave-one-season-out.
Run: python scripts/research/predictor_horse_race.py
"""
import os, sys, json
import numpy as np, pandas as pd
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import nhl_api, compute
HIST = os.path.join(ROOT, "cache", "history"); compute.CACHE = HIST; nhl_api.CACHE = HIST
SEASONS = [20212022, 20222023, 20232024, 20242025, 20252026]

def stats(d):
    out = {}
    for t, x in d.groupby("team"):
        a = d[d.opp == t]; gp = x.game.nunique(); e, ea = x[x.ev5], a[a.ev5]
        out[t] = dict(gd=(x.goal.sum() - a.goal.sum()) / gp,
                      gd5=(e.goal.sum() - ea.goal.sum()) / gp,
                      fen5=100 * len(e) / (len(e) + len(ea)),
                      xg5=100 * e.xg.sum() / (e.xg.sum() + ea.xg.sum()),
                      xgd=(x.xg.sum() - a.xg.sum()) / gp,
                      st=((x.xg.sum() - e.xg.sum()) - (a.xg.sum() - ea.xg.sum())) / gp,
                      fin=(x.goal.sum() - x.xg.sum()) / gp, sv=(a.xg.sum() - a.goal.sum()) / gp)
    return pd.DataFrame(out).T.astype(float)

rows = []
for season in SEASONS:
    df, _, _ = compute.parse(compute.load_games(season)); df = compute.add_xg(df)
    df = df[(df.game % 1000000 < 30000) & (df.opp_g == 1)]
    df["n"] = df.groupby("team").game.rank(method="dense")
    for N in (10, 20, 30, 41):
        S = stats(df[df.n <= N]); later = df[df.n > N]; y = {}
        for t, x in later.groupby("team"):
            g = set(x.game); a = later[(later.opp == t) & later.game.isin(g)]
            y[t] = (x.goal.sum() - a.goal.sum()) / len(g)
        S["y"] = pd.Series(y); S["season"] = season; S["N"] = N; rows.append(S)
    print(season, flush=True)
D = pd.concat(rows)
MODELS = {"goal diff": ["gd"], "5v5 shot volume (Fenwick)": ["fen5"], "5v5 xG share": ["xg5"],
          "all-situation xG diff": ["xgd"], "goal diff + volume": ["gd", "fen5"],
          "xG diff + goal diff": ["xgd", "gd"], "5v5 xG share + special teams xG": ["xg5", "st"],
          "xG (5v5 + ST) + finishing + goalie": ["xg5", "st", "fin", "sv"],
          "volume + 5v5 xG share + ST": ["fen5", "xg5", "st"]}
res = {}
for N in (10, 20, 30, 41):
    X0 = D[D.N == N]; res[N] = {}
    for name, cols in MODELS.items():
        pred = pd.Series(index=X0.index, dtype=float); sse = sst = 0
        for s in SEASONS:   # leave one season out
            tr, te = X0[X0.season != s], X0[X0.season == s]
            A = np.c_[np.ones(len(tr)), tr[cols]]; b = np.linalg.lstsq(A, tr.y, rcond=None)[0]
            p = np.c_[np.ones(len(te)), te[cols]] @ b
            sse += ((te.y - p) ** 2).sum(); sst += ((te.y - tr.y.mean()) ** 2).sum()
        res[N][name] = round(1 - sse / sst, 3)
json.dump(res, open(os.path.join(os.path.dirname(__file__), "predictor_horse_race.json"), "w"), indent=1)
print(pd.DataFrame(res).to_string())
