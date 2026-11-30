"""Offseason research: (re)train the xG model, refit score/venue weights, run the backtest.
Usage: python scripts/research/research.py 2022 2023 2024 --test 2025
Needs scikit-learn (pip install -r scripts/research/requirements.txt).
History lives in cache/history/ (git-ignored; one-time pull of ~1,312 games per season)."""
import argparse, datetime as dt, json, os, sys
import numpy as np, pandas as pd
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import nhl_api, fetch, compute
from feats import build, train_mask
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import log_loss, roc_auc_score

ap = argparse.ArgumentParser(); ap.add_argument("train", nargs="+", type=int); ap.add_argument("--test", type=int, required=True)
ap.add_argument("--write", action="store_true", help="overwrite pipeline/xg_model.json and sv_weights.json")
a = ap.parse_args()
seasons = [int(f"{y}{y+1}") for y in a.train + [a.test]]
HIST = os.path.join(ROOT, "cache", "history")
nhl_api.CACHE = HIST; fetch.CACHE = HIST; compute.CACHE = HIST
frames, tois = [], []
for s in seasons:
    games = fetch.schedule(s, dt.date(int(str(s)[4:]), 7, 1))
    fetch.pbp(s, games)
    df, toi, _ = compute.parse(compute.load_games(s)); df["season"] = s; toi["season"] = s
    frames.append(df); tois.append(toi)
nhl_api.log_calls(" (history)")
df = pd.concat(frames, ignore_index=True); toi = pd.concat(tois, ignore_index=True)
test = int(f"{a.test}{a.test+1}")
u = df[train_mask(df)]; X = build(u); y = u.goal.values
tr = (u.season != test).values; te = ~tr
sc = StandardScaler().fit(X[tr]); lr = LogisticRegression(C=1.0, max_iter=3000).fit(sc.transform(X[tr]), y[tr])
p = lr.predict_proba(sc.transform(X[te]))[:, 1]
print(f"test season {test}: logloss {log_loss(y[te], p):.4f}  AUC {roc_auc_score(y[te], p):.4f}  xG/goals {p.sum():.0f}/{y[te].sum()}")
coef = lr.coef_[0] / sc.scale_; icpt = lr.intercept_[0] - np.sum(lr.coef_[0] * sc.mean_ / sc.scale_)
model = {"intercept": float(icpt), "coef": dict(zip(X.columns, map(float, coef))), "trained_on": a.train, "tested_on": a.test}
# score/venue weights from 5v5 events across all loaded seasons
compute.MODEL = model; df = compute.add_xg(df); e = df[df.ev5]; W = {}
for col, ser in [("xg", e.xg), ("corsi", pd.Series(1.0, index=e.index))]:
    g = ser.groupby([e.hsd, e.ishome]).sum().unstack(); ph = g[1] / (g[0] + g[1])
    W[col] = {int(s): [0.5 / ph[s], 0.5 / (1 - ph[s])] for s in ph.index}
if a.write:
    json.dump(model, open(os.path.join(ROOT, "pipeline", "xg_model.json"), "w"), indent=1)
    json.dump(W, open(os.path.join(ROOT, "pipeline", "sv_weights.json"), "w"), indent=1)
    print("wrote pipeline/xg_model.json and sv_weights.json")
# backtest: first 25 games -> rest-of-season goal share
compute.SV = {k: {int(s): v for s, v in d.items()} for k, d in W.items()}
rows = []
for s in seasons:
    d = df[df.season == s]; t = toi[toi.season == s]
    order = pd.concat([t[["game", "home"]].rename(columns={"home": "tm"}), t[["game", "away"]].rename(columns={"away": "tm"})]).drop_duplicates().sort_values("game")
    order["n"] = order.groupby("tm").cumcount()
    for tm, grp in order.groupby("tm"):
        g1, g2 = set(grp[grp.n < 25].game), set(grp[grp.n >= 25].game)
        e1 = d[d.ev5 & d.game.isin(g1) & ((d.team == tm) | (d.opp == tm))]
        w = e1.xg * compute.sv_w(e1, "xg")
        f, ag = w[e1.team == tm].sum(), w[e1.opp == tm].sum()
        d2 = d[d.game.isin(g2)]; gf, ga = d2[d2.team == tm].goal.sum(), d2[d2.opp == tm].goal.sum()
        d1 = d[d.game.isin(g1)]; gf1, ga1 = d1[d1.team == tm].goal.sum(), d1[d1.opp == tm].goal.sum()
        rows.append(dict(axg=f / (f + ag), gf1=gf1 / (gf1 + ga1), target=gf / (gf + ga)))
r = pd.DataFrame(rows)
print(f"backtest ({len(r)} team-seasons): r(adj xG% first 25 -> rest GF%) = {np.corrcoef(r.axg, r.target)[0,1]:.3f}; "
      f"r(GF% first 25 -> rest) = {np.corrcoef(r.gf1, r.target)[0,1]:.3f}")
