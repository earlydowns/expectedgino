"""Are home/road splits in power-play xG/60 real? Per team-game: 5v4 PP xG and 5v4 PP seconds (the ha card's definition).
Tests: split-half reliability of the home-minus-road gap, observed spread vs shuffled-venue noise, checkpoint
persistence, year to year, and the league-wide home vs road PP rate and PP time.
Run: python scripts/research/pp_home_road.py"""
import os, sys, json
import numpy as np, pandas as pd
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import nhl_api, compute
HIST = os.path.join(ROOT, "cache", "history"); compute.CACHE = HIST; nhl_api.CACHE = HIST
SEASONS = [20212022, 20222023, 20232024, 20242025, 20252026]
rows = []
for s in SEASONS:
    df, toi, _ = compute.parse(compute.load_games(s)); df = compute.add_xg(df)
    df = df[df.game % 1000000 < 30000]; toi = toi[toi.game % 1000000 < 30000]
    u = df[df.ev.isin(compute.UNB) & (df.opp_g == 1)]
    pp = u[(u.own_sk == 5) & (u.opp_sk == 4)]
    px = pp.groupby(["game", "team"]).xg.sum()
    hs = toi[toi.sit == "1451"].groupby("game").sec.sum(); as_ = toi[toi.sit == "1541"].groupby("game").sec.sum()
    gm = toi[["game", "home", "away"]].drop_duplicates()
    for _, r in gm.iterrows():
        for t, home, sec in ((r.home, 1, hs.get(r.game, 0)), (r.away, 0, as_.get(r.game, 0))):
            rows.append(dict(season=s, game=r.game, team=t, home=home, sec=float(sec), xg=float(px.get((r.game, t), 0.0))))
    print(s, flush=True)
G = pd.DataFrame(rows).sort_values(["season", "team", "game"]); G["n"] = G.groupby(["season", "team"]).cumcount() + 1
rate = lambda d: 3600 * d.xg.sum() / d.sec.sum() if d.sec.sum() > 0 else np.nan
gap = lambda d: rate(d[d.home == 1]) - rate(d[d.home == 0])
out = {}
out["league"] = {int(s): dict(home_rate=round(rate(X[X.home == 1]), 2), road_rate=round(rate(X[X.home == 0]), 2),
                 home_pp_min_pg=round(X[X.home == 1].sec.mean() / 60, 2), road_pp_min_pg=round(X[X.home == 0].sec.mean() / 60, 2)) for s, X in G.groupby("season")}
# PP minutes per team-season at each venue (sample size)
pm = G.groupby(["season", "team", "home"]).sec.sum() / 60
out["pp_minutes_per_venue_full_season"] = dict(mean=round(pm.mean(), 1), min=round(pm.min(), 1), max=round(pm.max(), 1))
# split half
sh = []
for (s, t), d in G.groupby(["season", "team"]):
    h, r = d[d.home == 1].reset_index(drop=True), d[d.home == 0].reset_index(drop=True)
    sh.append((rate(h.iloc[::2]) - rate(r.iloc[::2]), rate(h.iloc[1::2]) - rate(r.iloc[1::2]), rate(d.iloc[::2]), rate(d.iloc[1::2])))
sh = pd.DataFrame(sh, columns=["a", "b", "oa", "ob"]).dropna()
out["split_half_r_gap"] = round(sh.a.corr(sh.b), 3); out["split_half_r_overall_pp_rate"] = round(sh.oa.corr(sh.ob), 3)
obs = G.groupby(["season", "team"]).apply(gap)
rng = np.random.default_rng(3); null = []
for _ in range(200):
    Gs = G.copy(); Gs["home"] = Gs.groupby(["season", "team"]).home.transform(lambda x: rng.permutation(x.values))
    null.append(Gs.groupby(["season", "team"]).apply(gap).std())
out["gap_sd_observed"] = round(obs.std(), 2); out["gap_sd_pure_noise"] = round(float(np.mean(null)), 2)
out["gap_abs_p90_observed"] = round(float(obs.abs().quantile(.9)), 2)
ck = {}
for N in (10, 20, 30, 41):
    x = pd.DataFrame([(gap(d[d.n <= N]), gap(d[d.n > N])) for _, d in G.groupby(["season", "team"])], columns=["a", "b"]).dropna()
    ck[N] = dict(r=round(x.a.corr(x.b), 3), sd_early=round(x.a.std(), 2))
out["checkpoint_gap_to_rest"] = ck
pv = obs.unstack(0); yy = [pv[a].corr(pv[b]) for a, b in zip(SEASONS, SEASONS[1:])]
out["year_to_year_r"] = [round(v, 3) for v in yy]
json.dump(out, open(os.path.join(os.path.dirname(__file__), "pp_home_road.json"), "w"), indent=1)
print(json.dumps(out, indent=1))
