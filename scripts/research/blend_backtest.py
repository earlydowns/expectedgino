"""Should team strength blend in actual goal differential as the season goes on?

Step 1 (slow, cached): for every regular-season game 2021-22 to 2025-26, each team's pre-game numbers from
games before that date, exactly as pipeline/tracker.py computes them: talent-adjusted xG differential per game
(xgd), net luck per game (net), plus goal differential per game (gd, shots at a goalie only) and games played.
Talent priors for each season come from its two prior seasons, as talent_prior.py builds them each summer.
Step 2: compare strength = (1 - w) * xgd + w * gd, with w = wmax * min(games / ramp, 1), on
  (a) predicting every game's winner (leave-one-season-out log loss), and
  (b) the tracker's own question: underrated team (bottom third net luck) vs overrated (top third) where the
      underrated team has the better strength, by tier.
Run: python scripts/research/blend_backtest.py
"""
import os, sys, json, glob
import numpy as np, pandas as pd
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import nhl_api, compute
HIST = os.path.join(ROOT, "cache", "history"); compute.CACHE = HIST; nhl_api.CACHE = HIST
SEASONS = [20212022, 20222023, 20232024, 20242025, 20252026]
OUT = os.path.join(os.path.dirname(__file__), "blend_games.csv")


def finals(season):
    res = {}
    for fn in glob.glob(os.path.join(HIST, "schedule", str(season), "*.json")):
        j = json.load(open(fn)); j = j.get("data", j)
        for day in j.get("gameWeek", []):
            for g in day["games"]:
                if g.get("gameType") == 2 and "score" in g.get("homeTeam", {}):
                    res[g["id"]] = (g["homeTeam"]["score"], g["awayTeam"]["score"],
                                    (g.get("gameOutcome") or {}).get("lastPeriodType", "REG"))
    return res


def prior(seasons):
    G, F = [], []
    for s in seasons:
        df, _, _ = compute.parse(compute.load_games(s)); df = compute.add_xg(df)
        ne = df[df.ev.isin(compute.UNB) & (df.opp_g == 1)]
        G.append(ne[ne.goalie.notna()][["goalie", "xg", "goal"]]); F.append(ne[ne.shooter.notna()][["shooter", "xg", "goal"]])
    g = pd.concat(G).groupby("goalie").agg(x=("xg", "sum"), g=("goal", "sum"), n=("xg", "size"))
    f = pd.concat(F).groupby("shooter").agg(x=("xg", "sum"), g=("goal", "sum"), n=("xg", "size"))
    pack = lambda d: {str(int(k)): [float(r.x), int(r.g), int(r.n)] for k, r in d.iterrows()}
    return dict(seasons=seasons, KG=3000, KF=500, goalies=pack(g), shooters=pack(f))


def rates(df, before):
    d = df[df.date < before]
    ne = d[d.ev.isin(compute.UNB) & (d.opp_g == 1)]
    gp = d.groupby("team").game.nunique()
    o = ne.groupby("team").agg(g=("goal", "sum"), x=("xg", "sum"))
    a = ne.groupby("opp").agg(g=("goal", "sum"), x=("xg", "sum"))
    gq, fq = compute.talent(d)
    out = {}
    for t, n in gp.items():
        if n < 10 or t not in o.index or t not in a.index: continue
        G_, F_ = gq.get(t, 0.0), fq.get(t, 0.0)
        out[t] = dict(n=int(n), net=((o.g[t] - o.x[t]) + (a.x[t] - a.g[t])) / n - F_ - G_,
                      xgd=(o.x[t] - a.x[t]) / n + F_ + G_, gd=(o.g[t] - a.g[t]) / n)
    return out


def build():
    rows = []
    for s in SEASONS:
        y = int(str(s)[:4]); P = prior([int(f"{y-2}{y-1}"), int(f"{y-1}{y}")])
        compute.load_talent_prior = lambda path=None, P=P: P
        df, _, _ = compute.parse(compute.load_games(s)); df = compute.add_xg(df)
        df = df[df.game % 1000000 < 30000]
        fin = finals(s)
        gm = df.groupby("game").agg(date=("date", "first")).join(
            df[df.ishome == 1].groupby("game").team.first().rename("home")).join(
            df[df.ishome == 0].groupby("game").team.first().rename("away")).dropna()
        for date, day in gm.groupby("date"):
            R = rates(df, date)
            if len(R) < 30: continue
            v = sorted(x["net"] for x in R.values()); lo, hi = np.quantile(v, 1 / 3), np.quantile(v, 2 / 3)
            for gid, r in day.iterrows():
                if r.home not in R or r.away not in R or gid not in fin: continue
                hs, as_, lpt = fin[gid]; H, A = R[r.home], R[r.away]
                rows.append(dict(season=s, date=date, game=gid, home=r.home, away=r.away, lo=lo, hi=hi,
                                 hn=H["n"], an=A["n"], hnet=H["net"], anet=A["net"], hxgd=H["xgd"], axgd=A["xgd"],
                                 hgd=H["gd"], agd=A["gd"], hwin=int(hs > as_), lpt=lpt))
        print(s, len(rows), flush=True)
    pd.DataFrame(rows).to_csv(OUT, index=False)


def strength(D, side, wmax, ramp):
    w = wmax * np.minimum(D[side + "n"] / ramp, 1)
    return (1 - w) * D[side + "xgd"] + w * D[side + "gd"]


def logloss(D, wmax, ramp):
    x = (strength(D, "h", wmax, ramp) - strength(D, "a", wmax, ramp)).values; y = D.hwin.values
    tot = 0
    for s in SEASONS:
        tr, te = (D.season != s).values, (D.season == s).values
        b = np.zeros(2)
        for _ in range(50):   # Newton steps for logistic regression on [1, x]
            X = np.c_[np.ones(tr.sum()), x[tr]]; p = 1 / (1 + np.exp(-X @ b))
            b += np.linalg.solve(X.T @ (X * (p * (1 - p))[:, None]) + 1e-9 * np.eye(2), X.T @ (y[tr] - p))
        p = 1 / (1 + np.exp(-(b[0] + b[1] * x[te]))); p = np.clip(p, 1e-6, 1 - 1e-6)
        tot += -(y[te] * np.log(p) + (1 - y[te]) * np.log(1 - p)).sum()
    return tot / len(D)


def tracker(D, wmax, ramp, t1=0.78):
    hs, as_ = strength(D, "h", wmax, ramp), strength(D, "a", wmax, ramp)
    hu, au = D.hnet <= D.lo, D.anet <= D.lo; ho, ao = D.hnet >= D.hi, D.anet >= D.hi
    home_under = hu & ao & (hs > as_); away_under = au & ho & (as_ > hs)
    edge = np.where(home_under, hs - as_, as_ - hs)
    won = np.where(home_under, D.hwin, 1 - D.hwin)
    out = {}
    for name, m in (("tier 1", home_under & (edge >= t1)), ("tier 2", home_under & (edge < t1)), ("tier 3", away_under),
                    ("all", home_under | away_under)):
        out[name] = dict(n=int(m.sum()), win=round(100 * won[m].mean(), 1) if m.sum() else None)
    return out


if __name__ == "__main__":
    if not os.path.exists(OUT): build()
    D = pd.read_csv(OUT)
    res = dict(games=len(D), base_rate_home=round(100 * D.hwin.mean(), 1), grid=[])
    for wmax in (0, 0.25, 0.5, 0.75, 1.0):
        for ramp in ((1,) if wmax in (0,) else (1, 20, 30, 41, 60)):
            res["grid"].append(dict(wmax=wmax, ramp=ramp, logloss=round(logloss(D, wmax, ramp), 5), tracker=tracker(D, wmax, ramp)))
    # by stage of season for the current model vs the best blend
    best = min(res["grid"], key=lambda r: r["logloss"]); res["best"] = dict(wmax=best["wmax"], ramp=best["ramp"])
    stage = {}
    m = np.minimum(D.hn, D.an)
    for lo_, hi_ in ((10, 20), (20, 30), (30, 41), (41, 60), (60, 82)):
        S = D[(m >= lo_) & (m < hi_)]
        stage[f"{lo_}-{hi_}"] = dict(n=len(S), current=round(logloss(S, 0, 1), 4), gd_only=round(logloss(S, 1, 1), 4),
                                     best=round(logloss(S, best["wmax"], best["ramp"]), 4))
    res["by_stage"] = stage
    json.dump(res, open(os.path.join(os.path.dirname(__file__), "blend_backtest.json"), "w"), indent=1)
    for r in res["grid"]:
        t = r["tracker"]
        print(f"wmax {r['wmax']:.2f} ramp {r['ramp']:>2}  logloss {r['logloss']:.5f}  " +
              "  ".join(f"{k} {v['win']}% of {v['n']}" for k, v in t.items()))
    print("best", res["best"]); print(json.dumps(stage, indent=1))
