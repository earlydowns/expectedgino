"""Compare raw 5v5, 'close'-filtered 5v5, and score-and-venue-adjusted 5v5 metrics
as predictors of rest-of-season goal share. Usage: python scripts/research/score_state_backtest.py"""
import os, sys, json
import numpy as np, pandas as pd
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import nhl_api, compute
HIST = os.path.join(ROOT, "cache", "history"); compute.CACHE = HIST; nhl_api.CACHE = HIST
SEASONS = [20222023, 20232024, 20242025, 20252026]
frames = []
for s in SEASONS:
    df, toi, _ = compute.parse(compute.load_games(s)); df["season"] = s; frames.append(compute.add_xg(df))
df = pd.concat(frames, ignore_index=True)
e = df[df.ev5].copy()
e["cf"] = 1.0
e["hd"] = np.where(e.xg >= 0.2, e.xg, 0.0)
e["rb"] = e.xg * e.reb
# 'close': tied at any time, or within one goal in periods 1-2 (classic definition)
e["close"] = (e.sd == 0) | ((e.sd.abs() <= 1) & (e.t < 2400))
METRICS = {"Shot volume (Corsi)": "cf", "Chance quality (xG)": "xg", "High danger": "hd", "Rebounds": "rb"}
# score/venue weights per metric, fit by leave-one-season-out so no season grades itself
def weights(d, col):
    g = d.groupby(["hsd", "ishome"])[col].sum().unstack(); p = g[1] / (g[0] + g[1])
    return {int(k): (0.5 / p[k], 0.5 / (1 - p[k])) for k in p.index}
for s in SEASONS:
    other = e[e.season != s]; m = e.season == s
    for name, col in METRICS.items():
        W = weights(other, col)
        e.loc[m, col + "_adj"] = e.loc[m, col] * [W[h][0] if i == 1 else W[h][1] for h, i in zip(e.loc[m, "hsd"], e.loc[m, "ishome"])]
print(f"close-state share of 5v5 events: {e.close.mean():.1%}")
def run(split):
    rows = []
    for s in SEASONS:
        d = df[df.season == s]; es = e[e.season == s]
        g = pd.concat([d[["game", "date", "team"]].rename(columns={"team": "tm"}), d[["game", "date", "opp"]].rename(columns={"opp": "tm"})]).drop_duplicates()
        g = g.sort_values(["tm", "date", "game"]); g["n"] = g.groupby("tm").cumcount()
        for tm, grp in g.groupby("tm"):
            g1, g2 = set(grp[grp.n < split].game), set(grp[grp.n >= split].game)
            a = es[es.game.isin(g1)]; F, A = a.team == tm, a.opp == tm
            r = {}
            for name, col in METRICS.items():
                sh = lambda f, x: f[F].sum() / (f[F].sum() + f[A].sum())
                r[(name, "raw")] = sh(a[col], None)
                r[(name, "close only")] = a.loc[F & a.close, col].sum() / (a.loc[(F | A) & a.close, col].sum())
                r[(name, "score-adjusted")] = sh(a[col + "_adj"], None)
            d2 = d[d.game.isin(g2)]; gf, ga = (d2.team == tm).astype(int) @ d2.goal, (d2.opp == tm).astype(int) @ d2.goal
            r["target"] = gf / (gf + ga); rows.append(r)
    R = pd.DataFrame(rows)
    out = pd.DataFrame({k: [np.corrcoef(R[k], R.target)[0, 1]] for k in R.columns if k != "target"}).T
    out.index = pd.MultiIndex.from_tuples(out.index); return out[0].unstack()[["raw", "close only", "score-adjusted"]]
res = {}
for split in (15, 25, 41):
    t = run(split); res[split] = t
    print(f"\nFirst {split} games -> rest-of-season goal share (r, 128 team-seasons)\n{t.round(3).to_string()}")
json.dump({str(k): v.round(3).to_dict(orient="index") for k, v in res.items()}, open(os.path.join(ROOT, "scripts", "research", "score_state_backtest.json"), "w"), indent=1)
