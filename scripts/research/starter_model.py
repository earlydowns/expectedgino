"""Train and backtest the goalie start-probability model.
Usage: python scripts/research/starter_model.py [--write]"""
import os, sys, json, numpy as np, pandas as pd
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import starters
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss
HIST = os.path.join(ROOT, "cache", "history")
SEASONS = [20222023, 20232024, 20242025, 20252026]
rows = []
for s in SEASONS:
    H = starters.history(HIST, s)
    for tm, ht in H.groupby("team"):
        ht = ht.reset_index(drop=True)
        for i, r in ht.iterrows():
            if i < 3 or not r.starter or len(r.dressed) < 2 or r.starter not in r.dressed: continue
            for f in starters.features(ht.iloc[:i], r.date, r.home, r.dressed):
                f.update(season=s, key=f"{r.game}-{tm}", y=int(f["goalie"] == r.starter)); rows.append(f)
D = pd.DataFrame(rows)
print("candidate rows", len(D), "| team-games", D.key.nunique(), "| starter share among dressed", round(D.y.mean(), 3))
tr, te = D.season != 20252026, D.season == 20252026
lr = LogisticRegression(C=1.0, max_iter=2000).fit(D.loc[tr, starters.FEATS], D.loc[tr, "y"])
model = {"intercept": float(lr.intercept_[0]), "coef": dict(zip(starters.FEATS, map(float, lr.coef_[0])))}
# temperature-scale the per-team softmax on the training seasons (calibration)
Tr = D[tr]; grp = list(Tr.groupby("key"))
def ll(temp):
    m = dict(model, temp=temp); tot = 0
    for k, g in grp:
        pr = starters.predict(m, g[starters.FEATS + ["goalie"]].to_dict("records"))
        tot -= np.log(max(1e-6, pr[g.goalie[g.y == 1].iloc[0]]))
    return tot / len(grp)
best = min((ll(t), t) for t in (1.0, 1.2, 1.4, 1.6, 1.8, 2.0, 2.3)); model["temp"] = best[1]
print("temperature", best[1], "train log loss", round(best[0], 4))
T = D[te].copy()
T["p"] = 0.0
for k, grp in T.groupby("key"):
    pr = starters.predict(model, grp[starters.FEATS + ["goalie"]].to_dict("records"))
    T.loc[grp.index, "p"] = [pr[g] for g in grp.goalie]
def acc(score):
    return T.assign(s=score).sort_values("s", ascending=False).groupby("key").head(1).y.mean()
print(f"\nTest season 2025-26 ({T.key.nunique()} team-games):")
print(f"  model top pick correct        {acc(T.p):.1%}   log loss {log_loss(T.y, T.p.clip(1e-4, 1-1e-4)):.3f}")
print(f"  baseline: most starts so far  {acc(T.share_season):.1%}")
print(f"  baseline: started last game   {acc(T.started_prev + 0.01 * T.share_season):.1%}")
b2b = T[T.b2b == 1]
print(f"  on back-to-back second nights ({b2b.key.nunique()} team-games): model {b2b.assign(s=b2b.p).sort_values('s', ascending=False).groupby('key').head(1).y.mean():.1%}"
      f" vs most-starts {b2b.assign(s=b2b.share_season).sort_values('s', ascending=False).groupby('key').head(1).y.mean():.1%}")
cal = T.assign(b=pd.cut(T.p, [0, .2, .4, .6, .8, 1])).groupby("b", observed=True).agg(pred=("p", "mean"), actual=("y", "mean"), n=("y", "size"))
print("  calibration:\n" + cal.round(3).to_string())
for k, v in model["coef"].items(): print(f"    {k:14s} {v:+.3f}")
if "--write" in sys.argv:
    json.dump(model, open(os.path.join(ROOT, "pipeline", "starter_model.json"), "w"), indent=1); print("wrote pipeline/starter_model.json")
