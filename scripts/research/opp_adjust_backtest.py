"""Does adjusting for opponents faced make early-season xG share more predictive?
First N games (score-adjusted 5v5 xG, raw vs opponent-adjusted) -> rest-of-season goal share."""
import os, sys, numpy as np, pandas as pd
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import compute
compute.CACHE = os.path.join(ROOT, "cache", "history")
SEASONS = [20222023, 20232024, 20242025, 20252026]
data = {}
for s in SEASONS:
    df, toi, _ = compute.parse(compute.load_games(s)); df = compute.add_xg(df)
    df["axg"] = 0.0; m = df.ev5; df.loc[m, "axg"] = df.loc[m, "xg"] * compute.sv_w(df[m], "xg")
    data[s] = (df, toi)
for N in (10, 15, 25, 41):
    rows = []
    for s, (df, toi) in data.items():
        g = pd.concat([toi[["game", "home"]].rename(columns={"home": "tm"}), toi[["game", "away"]].rename(columns={"away": "tm"})]).drop_duplicates().sort_values("game")
        g["n"] = g.groupby("tm").cumcount()
        first = {t: set(x[x.n < N].game) for t, x in g.groupby("tm")}; rest = {t: set(x[x.n >= N].game) for t, x in g.groupby("tm")}
        # each team's own first-N window; opponents rated on their own first-N windows too
        off, dfn, sec = {}, {}, {}
        e = df[df.ev5]
        for t in first:
            ef = e[e.game.isin(first[t])]; tt = toi[toi.game.isin(first[t]) & (toi.sit == "1551")]
            sec[t] = tt.sec.sum(); off[t] = ef.axg[ef.team == t].sum() / sec[t] * 3600; dfn[t] = ef.axg[ef.opp == t].sum() / sec[t] * 3600
        w = {}
        for t in first:
            tt = toi[toi.game.isin(first[t]) & (toi.sit == "1551")]
            for _, r in tt.groupby(["home", "away"]).sec.sum().reset_index().iterrows():
                o = r.away if r.home == t else r.home; w.setdefault(t, {})[o] = w.get(t, {}).get(o, 0) + r.sec
        A = {a: compute.opp_adjust(off, dfn, w, alpha=a) for a in (0.25, 0.5, 1.0)}
        for t in first:
            d2 = df[df.game.isin(rest[t])]; gf, ga = d2.goal[d2.team == t].sum(), d2.goal[d2.opp == t].sum()
            rows.append(dict(raw=off[t] / (off[t] + dfn[t]), **{f'adj{a}': A[a][0][t] / (A[a][0][t] + A[a][1][t]) for a in A}, target=gf / (gf + ga)))
    R = pd.DataFrame(rows)
    print(f"first {N:2d} games: " + " | ".join(f"{c} r={np.corrcoef(R[c], R.target)[0,1]:.3f}" for c in R.columns if c != "target"))
