"""Are a team's home/road splits real, and when do they become usable?

For each season: per-game 5v5 xG for/against and all-situation goals for every team.
1. Split-half reliability of the home-minus-road gap (odd vs even home games, odd vs even road games).
2. Checkpoints: gap after the team's first N games vs gap over the rest of the season.
3. Season to season: full-season gap vs next season's gap (same team).
4. Usefulness: predicting the rest-of-season 5v5 xG share in each home and road game, comparing
   (a) team's overall xG share so far + the league home edge, versus
   (b) team's own home (or road) xG share so far, versus
   (c) a blend that shrinks the team's gap toward the league edge.
Run: python scripts/research/home_road_stability.py
"""
import os, sys, json
import numpy as np, pandas as pd
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import nhl_api, compute
HIST = os.path.join(ROOT, "cache", "history"); compute.CACHE = HIST; nhl_api.CACHE = HIST
SEASONS = [20212022, 20222023, 20232024, 20242025, 20252026]


def game_table(season):
    df, toi, _ = compute.parse(compute.load_games(season)); df = compute.add_xg(df)
    df = df[df.game % 1000000 < 30000]  # regular season only
    ev = df[df.ev5]
    xf = ev.groupby(["game", "team"]).xg.sum()
    gl = df.groupby(["game", "team"]).goal.sum()
    meta = df.groupby(["game", "team"]).agg(date=("date", "first"), opp=("opp", "first"), home=("ishome", "first"))
    g = meta.join(xf.rename("xf")).join(gl.rename("gf")).fillna(0).reset_index()
    o = g[["game", "team", "xf", "gf"]].rename(columns={"team": "opp", "xf": "xa", "gf": "ga"})
    g = g.merge(o, on=["game", "opp"]).sort_values(["team", "date", "game"])
    g["n"] = g.groupby("team").cumcount() + 1
    g["season"] = season
    return g


def share(d):
    return 100 * d.xf.sum() / max(d.xf.sum() + d.xa.sum(), 1e-9)


def gap(d):  # home xG share minus road xG share
    h, r = d[d.home == 1], d[d.home == 0]
    return share(h) - share(r) if len(h) and len(r) else np.nan


G = pd.concat([game_table(s) for s in SEASONS]); print("games loaded", G.game.nunique())
out = {}

# league home edge by season
out["league_home_share"] = {int(s): round(share(G[(G.season == s) & (G.home == 1)]), 2) for s in SEASONS}

# 1. split-half reliability of the gap over a full season
rel = []
for (s, t), d in G.groupby(["season", "team"]):
    h, r = d[d.home == 1].reset_index(drop=True), d[d.home == 0].reset_index(drop=True)
    a = share(h.iloc[::2]) - share(r.iloc[::2]); b = share(h.iloc[1::2]) - share(r.iloc[1::2])
    rel.append((s, a, b))
rel = pd.DataFrame(rel, columns=["s", "a", "b"])
r_half = rel.groupby("s").apply(lambda x: x.a.corr(x.b)).round(3).to_dict()
r_pool = rel.a.corr(rel.b)
out["split_half_r_by_season"] = {int(k): v for k, v in r_half.items()}
out["split_half_r_pooled"] = round(r_pool, 3)
out["full_season_reliability"] = round(2 * r_pool / (1 + r_pool), 3) if r_pool > -1 else None

# same thing for overall xG share, as a yardstick of what a stable stat looks like
ov = []
for (s, t), d in G.groupby(["season", "team"]):
    d = d.reset_index(drop=True); ov.append((share(d.iloc[::2]), share(d.iloc[1::2])))
ov = pd.DataFrame(ov, columns=["a", "b"]); out["yardstick_overall_share_split_half_r"] = round(ov.a.corr(ov.b), 3)

# observed spread of full-season gaps vs pure noise (shuffle venue labels within team-season)
rng = np.random.default_rng(7)
obs = G.groupby(["season", "team"]).apply(gap)
null = []
for _ in range(200):
    Gs = G.copy(); Gs["home"] = Gs.groupby(["season", "team"]).home.transform(lambda x: rng.permutation(x.values))
    null.append(Gs.groupby(["season", "team"]).apply(gap).std())
out["gap_sd_observed"] = round(obs.std(), 2)
out["gap_sd_if_pure_noise"] = round(float(np.mean(null)), 2)
out["gap_true_sd_est"] = round(float(np.sqrt(max(obs.std() ** 2 - np.mean(null) ** 2, 0))), 2)

# 2. checkpoints: gap after N games vs rest of season
ck = {}
for N in (10, 20, 30, 41, 60):
    rows = []
    for (s, t), d in G.groupby(["season", "team"]):
        a, b = gap(d[d.n <= N]), gap(d[d.n > N]); rows.append((a, b))
    x = pd.DataFrame(rows, columns=["a", "b"]).dropna()
    slope = np.polyfit(x.a, x.b, 1)[0]
    ck[N] = dict(r=round(x.a.corr(x.b), 3), slope=round(slope, 3), n=len(x))
out["checkpoint_gap_to_rest"] = ck

# 3. season to season
pv = obs.unstack(0)
yy = [pv[s].corr(pv[s2]) for s, s2 in zip(SEASONS, SEASONS[1:])]
out["year_to_year_r"] = {f"{s}->{s2}": round(r, 3) for (s, s2), r in zip(zip(SEASONS, SEASONS[1:]), yy)}
out["year_to_year_r_mean"] = round(float(np.mean(yy)), 3)

# 4. usefulness: predict each later game's 5v5 xG share (venue-specific)
res = {}
for N in (10, 20, 30, 41):
    err = {"overall+edge": [], "own split": [], "shrunk split": [], "overall only": []}
    for s in SEASONS:
        Gs = G[G.season == s]; edge = out["league_home_share"][int(s)] - 50
        for (t), d in Gs.groupby("team"):
            past, fut = d[d.n <= N], d[d.n > N]
            ov_, gp = share(past), gap(past)
            hs, rs = share(past[past.home == 1]), share(past[past.home == 0])
            for _, r in fut.iterrows():
                y = 100 * r.xf / max(r.xf + r.xa, 1e-9); w = r.xf + r.xa
                sgn = 1 if r.home == 1 else -1
                p1 = ov_ + sgn * edge
                p2 = hs if r.home == 1 else rs
                k = 0.15  # keep 15% of the team's own deviation from the league gap
                p3 = ov_ + sgn * (edge + k * (gp - 2 * edge) / 2)
                for key, p in (("overall+edge", p1), ("own split", p2), ("shrunk split", p3), ("overall only", ov_)):
                    err[key].append(w * (y - p) ** 2)
    res[N] = {k: round(float(np.sqrt(np.mean(v))), 3) for k, v in err.items()}
out["rest_of_season_rmse_weighted"] = res

json.dump(out, open(os.path.join(os.path.dirname(__file__), "home_road_stability.json"), "w"), indent=1)
print(json.dumps(out, indent=1))
