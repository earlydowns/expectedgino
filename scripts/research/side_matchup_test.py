"""Do teams have stable 'where we score from / where we allow' profiles, and do they combine
into matchup edges? Side = shooter's-eye left/right lane; position = roster position of shooter."""
import os, sys, gzip, glob, json
import numpy as np, pandas as pd
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import nhl_api, compute
HIST = os.path.join(ROOT, "cache", "history"); compute.CACHE = HIST
SEASONS = [20222023, 20232024, 20242025, 20252026]
fr = []
for s in SEASONS:
    df, _, _ = compute.parse(compute.load_games(s)); df["season"] = s
    pos = {}
    for fn in glob.glob(os.path.join(HIST, "pbp", str(s), "*.json.gz")):
        for pid, t, pc in json.load(gzip.open(fn, "rt"))["roster"]: pos[pid] = pc
    df["pos"] = df.shooter.map(pos); fr.append(compute.add_xg(df))
d = pd.concat(fr, ignore_index=True)
e = d[d.ev5 & d.ev.isin(compute.UNB) & d.yo.notna()].copy()
e["side"] = np.where(e.yo > 8, "L", np.where(e.yo < -8, "R", "C"))
e["half"] = e.game % 2  # odd/even games split
def shares(frame, by, key, val):
    t = frame.groupby([by, "season", "half", key])[val].sum().unstack(fill_value=0)
    return t.div(t.sum(axis=1), axis=0)
print("5v5 unblocked shots:", len(e), "| goals:", int(e.goal.sum()))
SKIP1=True
print("\n1) Is a team's profile a stable trait? (r between odd-game and even-game halves, 128 team-seasons)")
for label, key, cats in [("Lane (L/C/R)", "side", ["L", "R"]), ("Shooter position", "pos", ["L", "R", "D"])]:
    for val, vname in [("xg", "xG share"), ("goal", "goal share")]:
        for who, by in [("offense", "team"), ("defense allowed", "opp")]:
            sh = shares(e, by, key, val)
            for c in cats:
                a = sh.xs(0, level="half")[c]; b = sh.xs(1, level="half")[c]
                print(f"  {label:17s} {vname:10s} {who:16s} {c}: r = {np.corrcoef(a, b.reindex(a.index))[0,1]:+.2f}")
# 2) Matchup test: does opponent's allowed profile add anything beyond the offense's own profile?
# For each game, predict team's share of its 5v5 xG from the LEFT lane using season-to-date
# (other games) offense share, then add the opponent's allowed share.
rows = []
for s in SEASONS:
    es = e[e.season == s]
    off = es.groupby(["team"]).apply(lambda f: pd.Series({"L": f.xg[f.side == "L"].sum(), "tot": f.xg.sum()}))
    dfn = es.groupby(["opp"]).apply(lambda f: pd.Series({"L": f.xg[f.side == "L"].sum(), "tot": f.xg.sum()}))
    lg = es.xg[es.side == "L"].sum() / es.xg.sum()
    print(f"  {s}: league share of 5v5 xG from left lane {lg:.3f}")
    g = es.groupby(["game", "team", "opp"]).apply(lambda f: pd.Series({"L": f.xg[f.side == "L"].sum(), "tot": f.xg.sum(), "GL": f.goal[f.side == "L"].sum(), "G": f.goal.sum()})).reset_index()
    for _, r in g.iterrows():
        o = off.loc[r.team]; dd = dfn.loc[r.opp]
        oL = (o.L - r.L) / (o["tot"] - r["tot"])               # leave-this-game-out
        dL = (dd.L - r.L) / (dd["tot"] - r["tot"])
        rows.append(dict(season=s, obs=r.L / r["tot"] if r["tot"] > 0 else np.nan, w=r["tot"], off=oL, dfn=dL, lg=lg, GL=r.GL, G=r.G))
R = pd.DataFrame(rows).apply(pd.to_numeric, errors="coerce").dropna(); R = R[R.w > 0.3]
import numpy.linalg as la
def fit(cols):
    X = np.column_stack([np.ones(len(R))] + [R[c] for c in cols]); W = np.sqrt(R.w.values)
    b, *_ = la.lstsq(X * W[:, None], R.obs.values * W, rcond=None); pred = X @ b
    return b, np.average((R.obs - pred) ** 2, weights=R.w)
b0, m0 = fit([]); b1, m1 = fit(["off"]); b2, m2 = fit(["off", "dfn"])
print("\n2) Game-level matchup test: share of a team's 5v5 xG from the left lane", f"({len(R)} team-games)")
print(f"  league average only        weighted MSE {m0:.5f}")
print(f"  + team's own lane profile  weighted MSE {m1:.5f}  (coef {b1[1]:.2f})  improvement {100*(1-m1/m0):.1f}%")
print(f"  + opponent's allowed lane  weighted MSE {m2:.5f}  (coef {b2[2]:.2f})  extra improvement {100*(1-m2/m1):.1f}%")
