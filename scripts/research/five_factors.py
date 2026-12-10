"""Hockey 'five factors': how much does each drive goal differential?
Factors per team-season (empty-net shots and goals excluded, regular season):
 1 volume    5v5 unblocked shot share (Fenwick %)
 2 quality   5v5 xG per shot for minus against
 3 finishing goals minus xG for, per game (all situations)
 4 goalie    xG against minus goals against, per game (all situations)
 5 special   non-5v5 xG for minus against, per game (PP, PK, 4v4, 3v3)
Descriptive: full-season factors vs full-season GD/game.
Predictive: first-41-game factors vs games 42-82 GD/game.
Run: python scripts/research/five_factors.py
"""
import os, sys, json
import numpy as np, pandas as pd
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import nhl_api, compute
HIST = os.path.join(ROOT, "cache", "history"); compute.CACHE = HIST; nhl_api.CACHE = HIST
SEASONS = [20212022, 20222023, 20232024, 20242025, 20252026]
F = ["volume", "quality", "finishing", "goalie", "special"]

def factors(d):
    rows = {}
    for t, x in d.groupby("team"):
        a = d[d.opp == t]; gp = x.game.nunique()
        e, ea = x[x.ev5], a[a.ev5]; s, sa = x[~x.ev5], a[~a.ev5]
        rows[t] = dict(volume=100 * len(e) / (len(e) + len(ea)),
                       quality=100 * (e.xg.mean() - ea.xg.mean()),
                       finishing=(x.goal.sum() - x.xg.sum()) / gp,
                       goalie=(a.xg.sum() - a.goal.sum()) / gp,
                       special=(s.xg.sum() - sa.xg.sum()) / gp,
                       gd=(x.goal.sum() - a.goal.sum()) / gp, gp=gp)
    return pd.DataFrame(rows).T.astype(float)

desc, pred = [], []
for season in SEASONS:
    df, _, _ = compute.parse(compute.load_games(season)); df = compute.add_xg(df)
    df = df[(df.game % 1000000 < 30000) & (df.opp_g == 1)]   # goalie in net
    df["n"] = df.groupby("team").game.rank(method="dense")
    full = factors(df); full["season"] = season; desc.append(full)
    # first half: each team's first 41 games; second half outcome
    first = factors(df[df.n <= 41])
    later = df[df.n > 41]
    # GD in a team's games 42+: goals for in its games 42+ minus goals against in those same games
    gd2 = {}
    for t, x in later.groupby("team"):
        g = set(x.game); a = df[(df.opp == t) & df.game.isin(g)]
        gd2[t] = (x.goal.sum() - a.goal.sum()) / len(g)
    first["gd_next"] = pd.Series(gd2); first["season"] = season; pred.append(first)
    print(season, "done", flush=True)

def fit(D, y):
    Z = (D[F] - D[F].mean()) / D[F].std(); Y = D[y]
    X = np.c_[np.ones(len(Z)), Z.values]; b = np.linalg.lstsq(X, Y.values, rcond=None)[0]
    r2 = 1 - ((Y - X @ b) ** 2).sum() / ((Y - Y.mean()) ** 2).sum()
    corr = Z.apply(lambda c: c.corr(Y))
    share = pd.Series(b[1:], F) * corr / Y.std()  # Pratt importance; sums to R2
    return dict(r2=round(r2, 3), beta_per_sd=dict(zip(F, np.round(b[1:], 3))),
                corr=corr.round(3).to_dict(), share_of_r2=(share / r2).round(3).to_dict())

D = pd.concat(desc); P = pd.concat(pred)
# stability: how well each factor in the first half predicts itself in the second half
out = dict(team_seasons=len(D), describe_gd=fit(D, "gd"), predict_second_half_gd=fit(P, "gd_next"),
           sd=D[F].std().round(3).to_dict())
# each factor alone predicting second-half GD
out["predict_single_factor_r"] = {f: round(P[f].corr(P.gd_next), 3) for f in F}
json.dump(out, open(os.path.join(os.path.dirname(__file__), "five_factors.json"), "w"), indent=1)
print(json.dumps(out, indent=1))
