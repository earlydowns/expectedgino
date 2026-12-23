"""Teams whose goals ran far behind their xG through ~39 games: how did the rest of the season go?
2017-18 to 2025-26. Luck = (goals for - xG for) + (xG against - goals against), shots at a goalie only.
Also a simple projection model: rest-of-season points % from first-39 points %, xG diff/gm and luck/gm.
Run: python scripts/research/unlucky_rest.py"""
import os, sys, json
import numpy as np, pandas as pd
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import nhl_api, compute
HIST = os.path.join(ROOT, "cache", "history"); compute.CACHE = HIST; nhl_api.CACHE = HIST
CG = pd.read_csv(os.path.join(ROOT, "pipeline", "coach_games_hist.csv"))
CG["pts"] = CG.res.map({"W": 2, "OTL": 1, "L": 0})
N = 39; rows = []
for s in sorted(CG.season.unique()):
    df, _, _ = compute.parse(compute.load_games(int(s))); df = compute.add_xg(df)
    u = df[df.ev.isin(compute.UNB) & (df.opp_g == 1)]
    g = u.groupby(["game", "team"]).agg(gf=("goal", "sum"), xf=("xg", "sum")).reset_index()
    c = CG[CG.season == s].sort_values(["date", "game"]).copy()
    c = c.merge(g.rename(columns={"gf": "g_ne", "xf": "x_ne"}), on=["game", "team"], how="left")
    c = c.merge(g.rename(columns={"team": "opp", "gf": "ga_ne", "xf": "xa_ne"}), on=["game", "opp"], how="left").fillna(0)
    for t, x in c.groupby("team"):
        x = x.reset_index(drop=True); a, b = x.iloc[:N], x.iloc[N:]
        if len(b) < 15: continue
        f = lambda y: dict(gp=len(y), ptspct=y.pts.sum() / (2 * len(y)), gd=(y.gf - y.ga).mean(), xgd=(y.x_ne - y.xa_ne).mean(),
                           luck=((y.g_ne - y.x_ne) + (y.xa_ne - y.ga_ne)).mean(), pts=int(y.pts.sum()))
        rows.append(dict(season=int(s), team=t, **{f"a_{k}": v for k, v in f(a).items()}, **{f"b_{k}": v for k, v in f(b).items()}))
    print(s, flush=True)
D = pd.DataFrame(rows); out = {"team_seasons": len(D)}
out["persistence_r"] = dict(luck=round(D.a_luck.corr(D.b_luck), 3), xgd=round(D.a_xgd.corr(D.b_gd), 3), gd=round(D.a_gd.corr(D.b_gd), 3), ptspct=round(D.a_ptspct.corr(D.b_ptspct), 3))
sel = D[(D.a_luck <= -0.45) & (D.a_xgd >= 0.25)]
out["unlucky_good"] = dict(n=len(sel), first_ptspct=round(sel.a_ptspct.mean(), 3), rest_ptspct=round(sel.b_ptspct.mean(), 3),
                           first_gd=round(sel.a_gd.mean(), 2), rest_gd=round(sel.b_gd.mean(), 2), first_luck=round(sel.a_luck.mean(), 2), rest_luck=round(sel.b_luck.mean(), 2),
                           improved=int((sel.b_ptspct > sel.a_ptspct).sum()),
                           teams=[f"{r.season // 10000}-{str(r.season)[6:]} {r.team}: {r.a_ptspct:.3f} -> {r.b_ptspct:.3f}" for r in sel.sort_values("a_luck").itertuples()])
X = np.c_[np.ones(len(D)), D.a_ptspct, D.a_xgd, D.a_luck]; b = np.linalg.lstsq(X, D.b_ptspct, rcond=None)[0]
res = D.b_ptspct - X @ b
out["model"] = dict(coef=dict(zip(["const", "ptspct", "xgd", "luck"], np.round(b, 4))), resid_sd=round(res.std(), 3),
                    r2=round(1 - (res ** 2).sum() / ((D.b_ptspct - D.b_ptspct.mean()) ** 2).sum(), 3))
json.dump(out, open(os.path.join(os.path.dirname(__file__), "unlucky_rest.json"), "w"), indent=1)
print(json.dumps(out, indent=1))
