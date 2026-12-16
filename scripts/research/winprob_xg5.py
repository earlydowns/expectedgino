"""Win probability and 5v5 xG share, 2021-22 to 2025-26 regular seasons.
(1) In-game: a team's 5v5 xG share in that game vs how often it won.
(2) Pre-game: each team's season-to-date 5v5 xG share (10+ games) -> home team's win %, by the difference.
Run: python scripts/research/winprob_xg5.py"""
import os, sys, json
import numpy as np, pandas as pd
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline")); sys.path.insert(0, os.path.dirname(__file__))
import nhl_api, compute
HIST = os.path.join(ROOT, "cache", "history"); compute.CACHE = HIST; nhl_api.CACHE = HIST
from blend_backtest import finals, SEASONS
rows = []
for s in SEASONS:
    df, _, _ = compute.parse(compute.load_games(s)); df = compute.add_xg(df); df = df[df.game % 1000000 < 30000]
    e = df[df.ev5]; fin = finals(s)
    x = e.groupby(["game", "ishome"]).xg.sum().unstack().fillna(0)
    meta = df.groupby("game").agg(date=("date", "first"))
    hm = df[df.ishome == 1].groupby("game").team.first(); aw = df[df.ishome == 0].groupby("game").team.first()
    for gid, r in x.iterrows():
        if gid not in fin or gid not in hm.index or gid not in aw.index: continue
        hs, as_, lpt = fin[gid]
        rows.append(dict(season=s, game=gid, date=meta.date[gid], home=hm[gid], away=aw[gid], hx=r.get(1, 0), ax=r.get(0, 0), hwin=int(hs > as_), lpt=lpt))
    print(s, flush=True)
G = pd.DataFrame(rows).sort_values(["date", "game"]).reset_index(drop=True)
out = {"games": len(G)}
# (1) in-game: both teams' perspectives
tg = pd.concat([pd.DataFrame(dict(share=100 * G.hx / (G.hx + G.ax), win=G.hwin, home=1)),
                pd.DataFrame(dict(share=100 * G.ax / (G.hx + G.ax), win=1 - G.hwin, home=0))]).dropna()
bins = [0, 30, 35, 40, 45, 50, 55, 60, 65, 70, 100]
tg["b"] = pd.cut(tg.share, bins, right=False)
out["in_game"] = [dict(range=f"{int(b.left)}-{int(b.right)}%", games=int(len(d)), win=round(100 * d.win.mean(), 1)) for b, d in tg.groupby("b", observed=True)]
out["in_game_won_xg_battle"] = round(100 * tg[tg.share > 50].win.mean(), 1)
# (2) pre-game season-to-date shares (games strictly before this date)
pre = []
for s, X in G.groupby("season"):
    acc = {}
    for date, day in X.groupby("date"):
        for _, r in day.iterrows():
            h, a = acc.get(r.home), acc.get(r.away)
            if h and a and h[2] >= 10 and a[2] >= 10:
                pre.append(dict(game=r.game, season=s, hs=100 * h[0] / (h[0] + h[1]), as_=100 * a[0] / (a[0] + a[1]), hwin=r.hwin))
        for _, r in day.iterrows():
            for t, f, ag in ((r.home, r.hx, r.ax), (r.away, r.ax, r.hx)):
                v = acc.setdefault(t, [0.0, 0.0, 0]); v[0] += f; v[1] += ag; v[2] += 1
P = pd.DataFrame(pre); P["d"] = P.hs - P.as_
b2 = [-100, -8, -5, -3, -1, 1, 3, 5, 8, 100]
P["b"] = pd.cut(P.d, b2, right=False)
out["pre_game_home_win_by_share_diff"] = [dict(diff=f"{b.left:+g} to {b.right:+g}", games=int(len(d)), home_win=round(100 * d.hwin.mean(), 1)) for b, d in P.groupby("b", observed=True)]
X = np.c_[np.ones(len(P)), P.d]; y = P.hwin.values; bb = np.zeros(2)
for _ in range(50):
    p = 1 / (1 + np.exp(-X @ bb)); bb += np.linalg.solve(X.T @ (X * (p * (1 - p))[:, None]), X.T @ (y - p))
out["pre_game_logistic"] = dict(intercept=round(bb[0], 4), per_point=round(bb[1], 4),
    examples={f"{d:+d}": round(100 / (1 + np.exp(-(bb[0] + bb[1] * d))), 1) for d in (-10, -5, 0, 5, 10)})
out["pre_game_games"] = len(P); out["home_win_overall"] = round(100 * G.hwin.mean(), 1)
P.to_csv("/tmp/pre5.csv", index=False)
json.dump(out, open(os.path.join(os.path.dirname(__file__), "winprob_xg5.json"), "w"), indent=1)
print(json.dumps(out, indent=1))
