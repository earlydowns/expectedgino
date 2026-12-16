"""Pre-game win probability: does adding rest and the starting goalie beat team xG alone, and is it calibrated?

For every regular-season game 2021-22 to 2025-26 (both teams 10+ games), pre-game only (games before that date):
  xgd     team talent-adjusted xG differential per game (tracker definition, usage-weighted goalies)
  start   the same, but with the ACTUAL starter's goaltending in place of the team's goalie mix
  proj    the same with a PROJECTED starter: whoever started most of the team's last 10, except on the 2nd night of a
          back-to-back, when the other goalie with the most of those starts is assumed
  rest    days since each team's previous game (0 = back-to-back)
Models are fit leave-one-season-out; we report log loss, Brier, accuracy and calibration by predicted decile.
Run: python scripts/research/winprob_model.py   (caches scripts/research/winprob_games.csv)
"""
import os, sys, json
import numpy as np, pandas as pd
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "pipeline")); sys.path.insert(0, H)
import nhl_api, compute
from blend_backtest import finals, prior, SEASONS, HIST
compute.CACHE = HIST; nhl_api.CACHE = HIST
OUT = os.path.join(H, "winprob_games.csv")


def ratings(df, before):
    d = df[df.date < before]
    ne = d[d.ev.isin(compute.UNB) & (d.opp_g == 1)]
    gp = d.groupby("team").game.nunique()
    o = ne.groupby("team").agg(g=("goal", "sum"), x=("xg", "sum")); a = ne.groupby("opp").agg(g=("goal", "sum"), x=("xg", "sum"))
    P = compute.load_talent_prior(); KG, KF = P["KG"], P["KF"]
    def est(col, pri, K, sign):
        cur = ne[ne[col].notna()].groupby(col).agg(x=("xg", "sum"), g=("goal", "sum"), n=("xg", "size")); out = {}
        for pid in set(cur.index.astype(int)) | set(int(k) for k in pri):
            px, pg_, pn = pri.get(str(pid), [0, 0, 0])
            cx, cg, cn = (cur.loc[pid].x, cur.loc[pid].g, cur.loc[pid].n) if pid in cur.index else (0, 0, 0)
            out[pid] = sign * ((cg + pg_) - (cx + px)) / (cn + pn + K)
        return out
    eg = est("goalie", P["goalies"], KG, -1); ef = est("shooter", P["shooters"], KF, 1)
    gq = ne[ne.goalie.notna()].assign(e=lambda x: x.goalie.astype(int).map(eg).fillna(0)).groupby("opp").e.sum() / gp
    fq = ne[ne.shooter.notna()].assign(e=lambda x: x.shooter.astype(int).map(ef).fillna(0)).groupby("team").e.sum() / gp
    sapg = ne.groupby("opp").size() / gp     # unblocked shots at a goalie against, per game
    R = {}
    for t, n in gp.items():
        if n < 10 or t not in o.index or t not in a.index: continue
        base = (o.x[t] - a.x[t]) / n + fq.get(t, 0)
        R[t] = dict(n=int(n), base=base, gq=gq.get(t, 0), sapg=sapg.get(t, 0))
    return R, eg


def build():
    rows = []
    for s in SEASONS:
        y = int(str(s)[:4]); P = prior([int(f"{y-2}{y-1}"), int(f"{y-1}{y}")])
        compute.load_talent_prior = lambda path=None, P=P: P
        df, _, _ = compute.parse(compute.load_games(s)); df = compute.add_xg(df); df = df[df.game % 1000000 < 30000]
        fin = finals(s)
        sg = df[df.ev.isin(["shot-on-goal", "goal"]) & df.goalie.notna()]
        starter = sg.sort_values("t").groupby(["game", "opp"]).goalie.first()    # first goalie to face a shot
        gm = df.groupby("game").agg(date=("date", "first")).join(df[df.ishome == 1].groupby("game").team.first().rename("home")).join(
            df[df.ishome == 0].groupby("game").team.first().rename("away")).dropna().sort_values("date")
        last, hist = {}, {}
        for date, day in gm.groupby("date"):
            R, eg = ratings(df, date)
            for gid, r in day.iterrows():
                rec = dict(season=s, game=gid, date=date, home=r.home, away=r.away)
                ok = gid in fin
                for side, t in (("h", r.home), ("a", r.away)):
                    prev = last.get(t); rest = (pd.Timestamp(date) - pd.Timestamp(prev)).days - 1 if prev else 3
                    st = starter.get((gid, t)); recent = hist.get(t, [])[-10:]
                    cnt = pd.Series(recent).value_counts() if recent else pd.Series(dtype=int)
                    proj = cnt.index[0] if len(cnt) else None
                    if rest == 0 and len(cnt) > 1 and recent and recent[-1] == proj: proj = cnt.index[1]
                    rec.update({f"{side}rest": rest, f"{side}start_known": int(st) if st == st and st is not None else -1,
                                f"{side}proj_ok": int(proj is not None and st == proj)})
                    if t in R and ok:
                        q = R[t]; gs = eg.get(int(st), 0) * q["sapg"] if st == st and st is not None else q["gq"]
                        gpj = eg.get(int(proj), 0) * q["sapg"] if proj is not None else q["gq"]
                        rec.update({f"{side}n": q["n"], f"{side}xgd": q["base"] + q["gq"], f"{side}start": q["base"] + gs, f"{side}proj": q["base"] + gpj})
                    else: ok = False
                if ok:
                    hs, as_, _ = fin[gid]; rec["hwin"] = int(hs > as_); rows.append(rec)
            for gid, r in day.iterrows():
                for t in (r.home, r.away):
                    last[t] = date; st = starter.get((gid, t))
                    if st == st and st is not None: hist.setdefault(t, []).append(int(st))
        print(s, len(rows), flush=True)
    pd.DataFrame(rows).to_csv(OUT, index=False)


def fit(X, y):
    b = np.zeros(X.shape[1])
    for _ in range(60):
        p = 1 / (1 + np.exp(-X @ b)); b += np.linalg.solve(X.T @ (X * (p * (1 - p))[:, None]) + 1e-9 * np.eye(X.shape[1]), X.T @ (y - p))
    return b


if __name__ == "__main__":
    if not os.path.exists(OUT): build()
    D = pd.read_csv(OUT)
    D["d_xgd"] = D.hxgd - D.axgd; D["d_start"] = D.hstart - D.astart; D["d_proj"] = D.hproj - D.aproj
    D["hb2b"] = (D.hrest == 0).astype(int); D["ab2b"] = (D.arest == 0).astype(int)
    D["restd"] = D.hrest.clip(0, 3) - D.arest.clip(0, 3)
    M = {"Team xG only": ["d_xgd"], "Team xG + back-to-backs": ["d_xgd", "hb2b", "ab2b"],
         "Team xG + rest days": ["d_xgd", "restd"],
         "Projected starter + back-to-backs": ["d_proj", "hb2b", "ab2b"],
         "Actual starter + back-to-backs (known goalies)": ["d_start", "hb2b", "ab2b"]}
    res, cal = {}, {}
    for name, cols in M.items():
        P = pd.Series(index=D.index, dtype=float)
        for s in SEASONS:
            tr, te = D.season != s, D.season == s
            b = fit(np.c_[np.ones(tr.sum()), D.loc[tr, cols].values], D.hwin[tr].values)
            P[te] = 1 / (1 + np.exp(-(np.c_[np.ones(te.sum()), D.loc[te, cols].values] @ b)))
        p = P.clip(1e-6, 1 - 1e-6).values; y = D.hwin.values
        res[name] = dict(logloss=round(float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean()), 4), brier=round(float(((p - y) ** 2).mean()), 4),
                         accuracy=round(float(100 * ((p > .5) == y).mean()), 1),
                         coef=[round(v, 4) for v in fit(np.c_[np.ones(len(D)), D[cols].values], y)])
        q = pd.qcut(p, 10, labels=False)
        cal[name] = [dict(pred=round(100 * p[q == k].mean(), 1), actual=round(100 * y[q == k].mean(), 1), n=int((q == k).sum())) for k in range(10)]
    out = dict(games=len(D), projected_starter_right=round(100 * (D.hproj_ok.mean() + D.aproj_ok.mean()) / 2, 1),
               b2b_share=round(100 * (D.hb2b.mean() + D.ab2b.mean()) / 2, 1),
               win_when=dict(home_b2b_only=round(100 * D[(D.hb2b == 1) & (D.ab2b == 0)].hwin.mean(), 1),
                             away_b2b_only=round(100 * D[(D.hb2b == 0) & (D.ab2b == 1)].hwin.mean(), 1),
                             neither=round(100 * D[(D.hb2b == 0) & (D.ab2b == 0)].hwin.mean(), 1)),
               models=res, calibration=cal)
    json.dump(out, open(os.path.join(H, "winprob_model.json"), "w"), indent=1)
    print(json.dumps({k: v for k, v in out.items() if k != "calibration"}, indent=1))
    for k in ("Team xG only", "Projected starter + back-to-backs"):
        print(k, [(c["pred"], c["actual"]) for c in cal[k]])
