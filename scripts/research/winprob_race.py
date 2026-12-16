"""Which pre-game rating best predicts NHL winners? Same 5,600-odd games (both teams 10+ games), leave-one-season-out.
Needs blend_games.csv (blend_backtest.py) and /tmp/pre5.csv (winprob_xg5.py).
Run: python scripts/research/winprob_race.py"""
import os, json, numpy as np, pandas as pd
H = os.path.dirname(os.path.abspath(__file__))
B = pd.read_csv(os.path.join(H, "blend_games.csv")); P = pd.read_csv("/tmp/pre5.csv")
D = B.merge(P[["game", "hs", "as_"]], on="game")
D["x5"] = D.hs - D.as_; D["xgd"] = D.hxgd - D.axgd; D["gd"] = D.hgd - D.agd
M = {"Home ice only": [], "5v5 xG share": ["x5"], "Goal differential": ["gd"],
     "xG differential (all situations, talent-adjusted)": ["xgd"],
     "5v5 xG share + goal differential": ["x5", "gd"], "xG diff + goal diff": ["xgd", "gd"]}
def fit(X, y):
    b = np.zeros(X.shape[1])
    for _ in range(60):
        p = 1 / (1 + np.exp(-X @ b)); b += np.linalg.solve(X.T @ (X * (p * (1 - p))[:, None]) + 1e-9 * np.eye(X.shape[1]), X.T @ (y - p))
    return b
res, coefs = {}, {}
for name, cols in M.items():
    ll = acc = br = 0
    for s in sorted(D.season.unique()):
        tr, te = D[D.season != s], D[D.season == s]
        Xtr = np.c_[np.ones(len(tr)), tr[cols].values]; Xte = np.c_[np.ones(len(te)), te[cols].values]
        b = fit(Xtr, tr.hwin.values); p = np.clip(1 / (1 + np.exp(-Xte @ b)), 1e-6, 1 - 1e-6); y = te.hwin.values
        ll += -(y * np.log(p) + (1 - y) * np.log(1 - p)).sum(); acc += ((p > .5) == y).sum(); br += ((p - y) ** 2).sum()
    n = len(D); res[name] = dict(logloss=round(ll / n, 4), brier=round(br / n, 4), pick_accuracy=round(100 * acc / n, 1))
    coefs[name] = [round(v, 4) for v in fit(np.c_[np.ones(n), D[cols].values], D.hwin.values)]
out = dict(games=len(D), results=res, coefficients=coefs)
json.dump(out, open(os.path.join(H, "winprob_race.json"), "w"), indent=1)
print(pd.DataFrame(res).T.sort_values("logloss").to_string()); print(coefs)
