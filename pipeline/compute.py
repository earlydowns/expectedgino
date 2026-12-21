"""Season play-by-play -> shot table -> own xG -> team & goalie metrics -> site/data/nhl.json"""
import glob, gzip, json, math, os, sys, datetime as dt
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
from feats import build
from nhl_api import ROOT, CACHE
import starters
HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = {"shot-on-goal", "goal", "missed-shot", "blocked-shot"}
UNB = ["goal", "shot-on-goal", "missed-shot"]
MODEL = json.load(open(os.path.join(HERE, "xg_model.json")))
SV = {k: {int(s): v for s, v in d.items()} for k, d in json.load(open(os.path.join(HERE, "sv_weights.json"))).items()}

def secs(t):
    m, s = t.split(":"); return int(m) * 60 + int(s)

def load_games(season):
    for fn in sorted(glob.glob(os.path.join(CACHE, "pbp", str(season), "*.json.gz"))):
        yield json.load(gzip.open(fn, "rt"))

def parse(games):
    shots, toi, pens = [], [], []
    for g in games:
        hid, aid = g["homeId"], g["awayId"]
        pteam = {p: t for p, t, _ in g["roster"]}
        ab = {hid: g["home"], aid: g["away"]}
        hs = as_ = 0; prev = None; prev_t = prev_sit = prev_per = None; acc = {}
        if any(not p.get("hds") for p in g["plays"] if p["e"] in ("shot-on-goal", "missed-shot", "goal")):
            # older feeds (2017-18) don't say which end the home team defends: infer it per period from
            # where the home team's shots land (they shoot at the end it attacks)
            side = {}
            for p in g["plays"]:
                d = p["d"]
                if p["e"] in ("shot-on-goal", "missed-shot", "goal") and d.get("xCoord") is not None and d.get("eventOwnerTeamId") is not None:
                    side.setdefault(p["per"], []).append(d["xCoord"] if d["eventOwnerTeamId"] == hid else -d["xCoord"])
            hds = {per: ("left" if sorted(v)[len(v) // 2] > 0 else "right") for per, v in side.items() if v}
            for p in g["plays"]:
                if not p.get("hds") and p["per"] in hds: p["hds"] = hds[p["per"]]
        for p in g["plays"]:
            if p["ptype"] == "SO": break
            d = p["d"]; per = p["per"]; ts = secs(p["t"])
            t = (per - 1) * 1200 + ts if per <= 3 else 3600 + (per - 4) * 300 + ts
            # time on ice by situation & score state
            if p["e"] == "period-start":
                prev_t, prev_per, prev_sit = ts, per, None
            else:
                if prev_t is not None and per == prev_per and prev_sit and len(prev_sit) == 4:
                    key = (prev_sit, max(-3, min(3, hs - as_)))
                    acc[key] = acc.get(key, 0) + max(0, ts - prev_t)
                prev_t, prev_per = ts, per
                if p["sit"] and len(p["sit"]) == 4: prev_sit = p["sit"]
            if p["e"] == "penalty" and d.get("typeCode") in ("MIN", "MAJ", "BEN"):
                tm = ab.get(d.get("eventOwnerTeamId"))
                if tm: pens.append((g["id"], tm, g["away"] if tm == g["home"] else g["home"]))
            if p["e"] in SHOTS:
                sh = d.get("shootingPlayerId") or d.get("scoringPlayerId")
                team = pteam.get(sh, d.get("eventOwnerTeamId")); x = d.get("xCoord"); y = d.get("yCoord"); sit = p["sit"]
                if team is None or x is None or y is None or not sit or len(sit) != 4:
                    prev = None; continue
                ag, ask, hsk, hg = (int(c) for c in sit)
                ishome = team == hid
                if p["hds"] in ("left", "right"):
                    har = p["hds"] == "left"; ar = har if ishome else not har; xo = x if ar else -x; yo = y if ar else -y
                else:
                    xo = abs(x); yo = None
                own_sk, opp_sk, opp_g, own_g = (hsk, ask, ag, hg) if ishome else (ask, hsk, hg, ag)
                sd = (hs - as_) if ishome else (as_ - hs)
                r = dict(game=g["id"], date=g["date"], team=g["home"] if ishome else g["away"], opp=g["away"] if ishome else g["home"],
                         ishome=int(ishome), ev=p["e"], t=t, x=xo, y=y, dist=math.hypot(89 - xo, y),
                         ang=math.degrees(math.atan2(abs(y), 89 - xo)), stype=d.get("shotType") or "unk",
                         own_sk=own_sk, opp_sk=opp_sk, opp_g=opp_g, own_g=own_g, sd=sd,
                         goalie=d.get("goalieInNetId"), goal=int(p["e"] == "goal"), yo=yo, shooter=sh)
                if prev:
                    r.update(pe=prev["e"], pdt=t - prev["t"], psame=int(prev.get("team") == team),
                             pdist=math.hypot(xo - prev["xo"], y - prev["yo"]) if prev.get("xo") is not None else None)
                shots.append(r)
                if p["e"] == "goal":
                    if ishome: hs += 1
                    else: as_ += 1
            team = d.get("eventOwnerTeamId"); x = d.get("xCoord"); y = d.get("yCoord")
            pv = {"e": p["e"], "t": t, "team": team, "xo": None}
            if x is not None and p["hds"] in ("left", "right") and team is not None and p["e"] not in ("period-start", "period-end", "stoppage"):
                ih = team == hid; har = p["hds"] == "left"; ar = har if ih else not har
                pv["xo"] = x if ar else -x; pv["yo"] = y
            prev = pv
        for (sit, sd), v in acc.items():
            toi.append((g["id"], g["home"], g["away"], sit, sd, v))
    return (pd.DataFrame(shots), pd.DataFrame(toi, columns=["game", "home", "away", "sit", "sd", "sec"]),
            pd.DataFrame(pens, columns=["game", "taken", "drawn"]))

def add_xg(df):
    X = build(df)
    z = MODEL["intercept"] + sum(X[k] * v for k, v in MODEL["coef"].items())
    unb = df.ev.isin(UNB)
    df["xg"] = np.where(unb & (df.opp_g == 1), 1 / (1 + np.exp(-z)), 0.0)
    df["reb"] = X.rebound.values
    df["rush"] = X.rush.values
    df["ev5"] = (df.own_sk == 5) & (df.opp_sk == 5) & (df.opp_g == 1) & (df.own_g == 1)
    df["hsd"] = np.where(df.ishome == 1, df.sd, -df.sd).clip(-3, 3)
    return df

def sv_w(d, col):
    return np.array([SV[col][s][0] if h == 1 else SV[col][s][1] for s, h in zip(d.hsd, d.ishome)])

def opp_adjust(off, dfn, pairs, iters=25, alpha=1.0):
    """Iterative ratio adjustment for opponents faced (like SRS, but multiplicative for rates).
    off/dfn: team -> raw rate for and against. pairs: team -> {opponent: weight (shared ice time)}.
    A team's attack is scaled by league average / average defense faced, and vice versa;
    opponents' ratings are themselves adjusted, so the loop runs to convergence."""
    lg = float(np.mean(list(off.values())))
    oa, da = dict(off), dict(dfn)
    for _ in range(iters):
        no, nd = {}, {}
        for t in off:
            w = pairs.get(t, {}); tot = sum(w.values()) or 1
            opp_d = sum(da[o] * x for o, x in w.items() if o in da) / tot
            opp_o = sum(oa[o] * x for o, x in w.items() if o in oa) / tot
            no[t] = off[t] * (lg / opp_d) ** alpha if opp_d else off[t]
            nd[t] = dfn[t] * (lg / opp_o) ** alpha if opp_o else dfn[t]
        oa, da = no, nd
    return oa, da

def pair_weights(toi, sits=("1551",)):
    w = {}
    for _, r in toi[toi.sit.isin(sits)].groupby(["home", "away"]).sec.sum().reset_index().iterrows():
        w.setdefault(r.home, {}); w.setdefault(r.away, {})
        w[r.home][r.away] = w[r.home].get(r.away, 0) + r.sec; w[r.away][r.home] = w[r.away].get(r.home, 0) + r.sec
    return w

def pct(vals, hib):
    s = sorted(vals.items(), key=lambda kv: kv[1], reverse=not hib)
    return {k: round(100 * i / (len(s) - 1)) for i, (k, _) in enumerate(s)}

def metrics(df, toi, pens, goalie_rows):
    def tsum(ch, ca):
        h = toi[toi.sit.isin(ch)].groupby("home").sec.sum(); a = toi[toi.sit.isin(ca)].groupby("away").sec.sum()
        return h.add(a, fill_value=0)
    t55, tpp, tpk = tsum(["1551"], ["1551"]), tsum(["1451"], ["1541"]), tsum(["1541"], ["1451"])
    tall = toi.groupby("home").sec.sum().add(toi.groupby("away").sec.sum(), fill_value=0)
    e = df[df.ev5].copy(); e["axg"] = e.xg * sv_w(e, "xg"); e["acf"] = sv_w(e, "corsi")
    e["hdxg"] = np.where(e.xg >= 0.2, e.xg, 0) * sv_w(e, "hd"); e["rbxg"] = e.xg * e.reb * sv_w(e, "rb")
    agg = dict(acf=("acf", "sum"), axg=("axg", "sum"), hd=("hdxg", "sum"), rb=("rbxg", "sum"), cf=("acf", "size"))
    F, A = e.groupby("team").agg(**agg), e.groupby("opp").agg(**agg)
    pp = df[(df.own_sk == 5) & (df.opp_sk == 4) & (df.opp_g == 1) & (df.own_g == 1)]
    ppf, ppa = pp.groupby("team").xg.sum(), pp.groupby("opp").xg.sum()
    nen = df[df.opp_g == 1].groupby("team").agg(g=("goal", "sum"), x=("xg", "sum"))
    gf, ga = df.groupby("team").goal.sum(), df.groupby("opp").goal.sum()
    taken, drawn = pens.groupby("taken").size(), pens.groupby("drawn").size()
    gp = pd.concat([toi[["game", "home"]].drop_duplicates().home, toi[["game", "away"]].drop_duplicates().away]).value_counts()
    T = {}
    for tm in sorted(F.index):
        r = lambda v, s: round(float(v) / float(s) * 3600, 3)
        T[tm] = dict(gp=int(gp[tm]), axgpct=round(100 * F.axg[tm] / (F.axg[tm] + A.axg[tm]), 1),
                     cfpct=round(100 * F.cf[tm] / (F.cf[tm] + A.cf[tm]), 1), gd=int(gf.get(tm, 0) - ga.get(tm, 0)),
                     o=dict(vol=r(F.acf[tm], t55[tm]), qual=r(F.axg[tm], t55[tm]), hd=r(F.hd[tm], t55[tm]), reb=r(F.rb[tm], t55[tm]),
                            st=r(ppf.get(tm, 0), tpp[tm]), fin=r(nen.g[tm] - nen.x[tm], tall[tm]), pen=r(drawn.get(tm, 0), tall[tm])),
                     d=dict(vol=r(A.acf[tm], t55[tm]), qual=r(A.axg[tm], t55[tm]), hd=r(A.hd[tm], t55[tm]), reb=r(A.rb[tm], t55[tm]),
                            st=r(ppa.get(tm, 0), tpk[tm]), pen=r(taken.get(tm, 0), tall[tm])))
    # strength of schedule: average opponent faced, with each opponent rated
    # on its games against everyone else (leave-one-out), 5v5 score-adjusted xG.
    pairF = e.groupby(["team", "opp"]).axg.sum()
    g55 = toi[toi.sit == "1551"].groupby(["game", "home", "away"]).sec.sum().reset_index()
    pt = {}
    for _, r in g55.iterrows():
        k = tuple(sorted((r.home, r.away))); pt[k] = pt.get(k, 0) + r.sec
    games_of = {}
    for _, r in g55.iterrows():
        games_of.setdefault(r.home, []).append(r.away); games_of.setdefault(r.away, []).append(r.home)
    def opp_rating(o, x):
        f = F.axg[o] - pairF.get((o, x), 0); a = A.axg[o] - pairF.get((x, o), 0)
        sec = float(t55[o]) - pt.get(tuple(sorted((o, x))), 0)
        return f / (f + a), f / sec * 3600, a / sec * 3600
    for tm in T:
        rs = [opp_rating(o, tm) for o in games_of.get(tm, []) if o in F.index]
        T[tm]["sos"] = dict(all=round(100 * float(np.mean([r[0] for r in rs])), 2),
                            off=round(float(np.mean([r[1] for r in rs])), 3), dfn=round(float(np.mean([r[2] for r in rs])), 3))
    for k, hib in (("all", True), ("off", True), ("dfn", False)):   # percentile: 100 = toughest schedule
        for tm, v in pct({tm: T[tm]["sos"][k] for tm in T}, hib).items(): T[tm].setdefault("sosp", {})[k] = v
    # style: pace, shot selection, rush reliance (5v5). Descriptive, not good/bad.
    u = e[e.ev.isin(UNB)]
    for tm in T:
        f, a_ = e[e.team == tm], e[e.opp == tm]; uf, ua = u[u.team == tm], u[u.opp == tm]; m = float(t55[tm]) / 3600
        T[tm]["s"] = dict(pace=round((len(f) + len(a_)) / m, 1), selF=round(float(uf.xg.mean()), 4), selA=round(float(ua.xg.mean()), 4),
                         ufpm=round(len(uf) / m, 1), uapm=round(len(ua) / m, 1),
                          rush=round(float(uf.xg[uf.rush == 1].sum() / uf.xg.sum()), 3), rushA=round(float(ua.xg[ua.rush == 1].sum() / ua.xg.sum()), 3))
    for k in ["pace", "selF", "selA", "rush", "rushA"]:
        for tm, v in pct({tm: T[tm]["s"][k] for tm in T}, True).items(): T[tm].setdefault("sp", {})[k] = v
    for k in ["vol", "qual", "hd", "reb", "st", "fin", "pen"]:
        for tm, v in pct({tm: T[tm]["o"][k] for tm in T}, True).items(): T[tm].setdefault("op", {})[k] = v
    for k in ["vol", "qual", "hd", "reb", "st", "pen"]:
        for tm, v in pct({tm: T[tm]["d"][k] for tm in T}, False).items(): T[tm].setdefault("dp", {})[k] = v
    # opponent-adjusted versions of the rate spokes (radar toggle)
    w55, wst = pair_weights(toi), pair_weights(toi, ("1451", "1541"))
    for k, w in (("vol", w55), ("qual", w55), ("hd", w55), ("reb", w55), ("st", wst)):
        oa, da = opp_adjust({t: T[t]["o"][k] for t in T}, {t: T[t]["d"][k] for t in T}, w, alpha=0.5)
        for t in T:
            T[t].setdefault("oa", {})[k] = round(oa[t], 3); T[t].setdefault("da", {})[k] = round(da[t], 3)
        for t, v in pct(oa, True).items(): T[t].setdefault("oap", {})[k] = v
        for t, v in pct(da, False).items(): T[t].setdefault("dap", {})[k] = v
    for t in T:
        for k in ("fin", "pen"):
            T[t]["oa"][k] = T[t]["o"][k]; T[t]["oap"][k] = T[t]["op"][k]
        T[t]["da"]["pen"] = T[t]["d"]["pen"]; T[t]["dap"]["pen"] = T[t]["dp"]["pen"]
        T[t]["axgpct_oa"] = round(100 * T[t]["oa"]["qual"] / (T[t]["oa"]["qual"] + T[t]["da"]["qual"]), 1)
    # home / road splits (raw: no venue adjustment, since venue is the point)
    games = toi[["game", "home", "away"]].drop_duplicates()
    ppv = df[(df.own_sk == 5) & (df.opp_sk == 4) & (df.opp_g == 1) & (df.own_g == 1)]
    for t in T:
        T[t]["ha"] = {}
        for v, h in (("home", 1), ("road", 0)):
            col = "home" if h else "away"
            gp = int((games[col] == t).sum())
            sec55 = float(toi[(toi.sit == "1551") & (toi[col] == t)].sec.sum())
            secpp = float(toi[(toi.sit == ("1451" if h else "1541")) & (toi[col] == t)].sec.sum())
            ef, ea = e[(e.team == t) & (e.ishome == h)], e[(e.opp == t) & (e.ishome == 1 - h)]
            gf = int(df[(df.team == t) & (df.ishome == h)].goal.sum()); ga = int(df[(df.opp == t) & (df.ishome == 1 - h)].goal.sum())
            ppx = float(ppv[(ppv.team == t) & (ppv.ishome == h)].xg.sum())
            T[t]["ha"][v] = dict(gp=gp, gf=round(gf / gp, 2), ga=round(ga / gp, 2),
                                 xgpct=round(100 * ef.xg.sum() / (ef.xg.sum() + ea.xg.sum()), 1),
                                 xgf=round(ef.xg.sum() / sec55 * 3600, 2), xga=round(ea.xg.sum() / sec55 * 3600, 2),
                                 pp=round(ppx / secpp * 3600, 2) if secpp else None, pace=round((len(ef) + len(ea)) / sec55 * 3600, 1))
    gx = df[(df.opp_g == 1) & df.goalie.notna() & df.ev.isin(UNB)].groupby("goalie").agg(xga=("xg", "sum"), ga=("goal", "sum"))
    G = []
    for r_ in goalie_rows:
        pid = r_["playerId"]
        if pid not in gx.index or not r_.get("timeOnIce"): continue
        gs = float(gx.xga[pid] - gx.ga[pid])
        G.append(dict(id=pid, name=r_["goalieFullName"], team=r_["teamAbbrevs"].split(",")[-1], gp=r_["gamesPlayed"],
                      gs=r_["gamesStarted"], gsax=round(gs, 1), g60=round(gs / r_["timeOnIce"] * 3600, 3), toi=r_["timeOnIce"]))
    pool = sorted(g["g60"] for g in G if g["gp"] >= 5)
    for g in G:
        g["pctl"] = int(max(0, min(100, round(100 * np.searchsorted(pool, g["g60"]) / max(1, len(pool) - 1)))))
    return T, G

def line(o):
    """Flatten a partner odds snapshot into moneyline, puck line and total."""
    if not o: return None
    def pick(side, desc):
        return next((x for x in o[side] if x["description"] == desc), None)
    out = {"partner": o["partner"], "asof": o["fetched"]}
    for side, k in (("awayOdds", "a"), ("homeOdds", "h")):
        ml, pl, ou = pick(side, "MONEY_LINE_2_WAY"), pick(side, "PUCK_LINE"), pick(side, "OVER_UNDER")
        if ml: out[k + "ml"] = int(ml["value"])
        if pl: out[k + "pl"] = [pl["qualifier"], int(pl["value"])]
        if ou and ou["qualifier"]:
            out["total"] = float(ou["qualifier"][1:]); out["over" if ou["qualifier"][0] == "O" else "under"] = int(ou["value"])
    return out

def goalie_per_shot(df, min_gp=5):
    """Goals saved above expected per 100 unblocked shots faced (all situations, empty net excluded).
    Needs no ice time, so it can be measured at any point of past seasons."""
    u = df[(df.opp_g == 1) & df.goalie.notna() & df.ev.isin(UNB)]
    g = u.groupby("goalie").agg(xga=("xg", "sum"), ga=("goal", "sum"), n=("xg", "size"), gp=("game", "nunique"))
    g = g[g.gp >= min_gp]
    return g.assign(g100=100 * (g.xga - g.ga) / g.n)

def hist_scale(T, G=None, df=None):
    """Place each team's spokes in the historical reference: all team-seasons from the last
    three completed seasons, measured at the same number of games played. 100 = better than
    every one of them. Returns the checkpoint used and the seasons, or None if no table."""
    path = os.path.join(HERE, "hist_ref.json")
    if not os.path.exists(path): return None
    H = json.load(open(path))
    gp = float(np.median([t["gp"] for t in T.values()]))
    n = min(H["checkpoints"], key=lambda c: abs(c - gp))
    R = H["ref"][str(n)]
    for side, out, hib in (("o", "oh", True), ("d", "dh", False), ("oa", "oah", True), ("da", "dah", False)):
        for k, ref in R[side].items():
            ref = np.asarray(ref); m = len(ref)
            for t in T:
                v = T[t][side][k]
                lo, hi = np.searchsorted(ref, v, "left"), np.searchsorted(ref, v, "right")
                below = (lo + hi) / 2                     # ties count half
                p = below / m if hib else (m - below) / m
                T[t].setdefault(out, {})[k] = int(round(100 * p))
                if (hib and v > ref[-1]) or (not hib and v < ref[0]):
                    T[t].setdefault("hx", {}).setdefault(side, {})[k] = "best"
                elif (hib and v < ref[0]) or (not hib and v > ref[-1]):
                    T[t].setdefault("hx", {}).setdefault(side, {})[k] = "worst"
    if G is not None and df is not None and R.get("g"):
        ref = np.asarray(R["g"]); m = len(ref)
        ps = goalie_per_shot(df, min_gp=1)
        for g in G:
            if g["id"] not in ps.index: continue
            v = float(ps.g100[g["id"]]); g["g100"] = round(v, 3)
            below = (np.searchsorted(ref, v, "left") + np.searchsorted(ref, v, "right")) / 2
            g["hpctl"] = int(round(100 * below / m))
            if v > ref[-1]: g["hx"] = "best"
            elif v < ref[0]: g["hx"] = "worst"
    # context for the spoke explainer: average and range at this point and over full seasons
    stat = lambda v: dict(avg=round(float(np.mean(v)), 3), lo=round(float(np.min(v)), 3), hi=round(float(np.max(v)), 3))
    F = H["ref"][str(H["checkpoints"][-1])]
    ctx = {span: {side: {k: stat(v) for k, v in src[side].items()} for side in ("o", "d", "oa", "da")} for span, src in (("now", R), ("full", F))}
    for span, src in (("now", R), ("full", F)):
        if src.get("g"): ctx[span]["g"] = stat(src["g"])
    return dict(n=n, full=H["checkpoints"][-1], seasons=H["seasons"], teams=len(R["o"]["qual"]), goalies=len(R.get("g", [])), ctx=ctx)

# arena locations (lat, lon) and standard UTC offset, for travel and time-zone changes
ARENA = {"ANA":(33.808,-117.877,-8),"BOS":(42.366,-71.062,-5),"BUF":(42.875,-78.876,-5),"CAR":(35.803,-78.722,-5),
 "CBJ":(39.969,-83.006,-5),"CGY":(51.037,-114.052,-7),"CHI":(41.881,-87.674,-6),"COL":(39.749,-105.008,-7),
 "DAL":(32.790,-96.810,-6),"DET":(42.341,-83.055,-5),"EDM":(53.547,-113.498,-7),"FLA":(26.158,-80.326,-5),
 "LAK":(34.043,-118.267,-8),"MIN":(44.945,-93.101,-6),"MTL":(45.496,-73.569,-5),"NSH":(36.159,-86.779,-6),
 "NJD":(40.734,-74.171,-5),"NYI":(40.723,-73.591,-5),"NYR":(40.750,-73.993,-5),"OTT":(45.297,-75.927,-5),
 "PHI":(39.901,-75.172,-5),"PIT":(40.439,-79.989,-5),"SEA":(47.622,-122.354,-8),"SJS":(37.333,-121.901,-8),
 "STL":(38.627,-90.203,-6),"TBL":(27.943,-82.452,-5),"TOR":(43.643,-79.379,-5),"UTA":(40.768,-111.901,-7),
 "VAN":(49.278,-123.109,-8),"VGK":(36.103,-115.178,-8),"WSH":(38.898,-77.021,-5),"WPG":(49.893,-97.144,-6)}

def miles(a, b):
    (la1, lo1, _), (la2, lo2, _) = ARENA[a], ARENA[b]
    p1, p2, dl = np.radians(la1), np.radians(la2), np.radians(lo2 - lo1)
    c = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return int(round(3958.8 * 2 * np.arcsin(np.sqrt(c))))

def game_logs(df, games_sched, G, n_last=10, n_next=5):
    """Per team: last n finished games with result, 5v5 score-adjusted xG share, all-situation xG and goals,
    starting goalie GSAx; next n games with rest days, back-to-backs and travel from the previous city."""
    gname = {g["id"]: g["name"] for g in G}
    e = df[df.ev.isin(UNB)].copy()
    e["axg"] = e.xg * sv_w(e, "xg")
    by = {}
    for (gm, tm), x in e.groupby(["game", "team"]):
        by[(gm, tm)] = x
    sched = sorted([g for g in games_sched], key=lambda g: (g["date"], g.get("start") or ""))
    out = {}
    for tm in ARENA:
        mine = [g for g in sched if tm in (g["away"], g["home"])]
        done = [g for g in mine if g["state"] in ("OFF", "FINAL") and g.get("as") is not None]
        todo = [g for g in mine if g["state"] not in ("OFF", "FINAL")]
        def ctx(g, prev):
            loc = g["home"]
            if prev is None: return dict(rest=None, b2b=False, mi=0, tz=0)
            rest = (dt.date.fromisoformat(g["date"]) - dt.date.fromisoformat(prev["date"])).days
            return dict(rest=rest, b2b=rest == 1, mi=miles(prev["home"], loc), tz=ARENA[loc][2] - ARENA[prev["home"]][2])
        last = []
        idx = {g["id"]: i for i, g in enumerate(mine)}
        for g in done[-n_last:]:
            home = g["home"] == tm; opp = g["away"] if home else g["home"]
            gf, ga = (g["hs"], g["as"]) if home else (g["as"], g["hs"])
            mf, mo = by.get((g["id"], tm)), by.get((g["id"], opp))
            if mf is None or mo is None: continue
            f5, o5 = mf[mf.ev5].axg.sum(), mo[mo.ev5].axg.sum()
            # starting goalie: faced the opponent's first unblocked shot on goal
            og = mo[mo.goalie.notna() & (mo.opp_g == 1)].sort_values("t")
            gid = int(og.goalie.iloc[0]) if len(og) else None
            gs = og[og.goalie == gid] if gid else og.iloc[0:0]
            i = idx[g["id"]]
            last.append(dict(date=g["date"], opp=opp, home=home, gf=int(gf), ga=int(ga),
                             ot=g.get("lpt") if g.get("lpt") in ("OT", "SO") else None,
                             x5=round(100 * f5 / (f5 + o5), 1) if f5 + o5 > 0 else None,
                             xf=round(float(mf.xg.sum()), 2), xa=round(float(mo.xg.sum()), 2),
                             g=gname.get(gid), gid=gid, gsax=round(float(gs.xg.sum() - gs.goal.sum()), 2) if gid else None,
                             b2b=ctx(g, mine[i - 1] if i else None)["b2b"]))
        nxt = []
        for g in todo[:n_next]:
            i = idx[g["id"]]; home = g["home"] == tm
            nxt.append(dict(id=g["id"], date=g["date"], start=g.get("start"), opp=g["away"] if home else g["home"], home=home,
                            **ctx(g, mine[i - 1] if i else None)))
        out[tm] = dict(last=last, next=nxt)
    return out

TALENT_PRIOR = os.path.join(HERE, "talent_prior.json")
MIN_PRIOR_GOALIES, MIN_PRIOR_SHOOTERS = 40, 300   # a full prior has ~100+ goalies and ~1,000 shooters


def load_talent_prior(path=TALENT_PRIOR):
    """Load and check pipeline/talent_prior.json. Raises instead of falling back to unadjusted ratings, so a
    missing, empty or truncated prior stops the run rather than silently producing numbers without talent."""
    fix = "regenerate it with scripts/research/talent_prior.py"
    if not os.path.exists(path):
        raise FileNotFoundError(f"{path} is missing; {fix}")
    try:
        P = json.load(open(path))
    except ValueError as e:
        raise ValueError(f"{path} is not valid JSON ({e}); {fix}") from e
    missing = [k for k in ("KG", "KF", "goalies", "shooters") if k not in P]
    if missing:
        raise ValueError(f"{path} lacks {', '.join(missing)}; {fix}")
    if not all(isinstance(P[k], (int, float)) and P[k] > 0 for k in ("KG", "KF")):
        raise ValueError(f"{path}: KG and KF must be positive numbers; {fix}")
    for k, lo in (("goalies", MIN_PRIOR_GOALIES), ("shooters", MIN_PRIOR_SHOOTERS)):
        v = P[k]
        if not isinstance(v, dict) or len(v) < lo:
            raise ValueError(f"{path}: {k} has {len(v) if isinstance(v, dict) else 'no'} entries, expected >= {lo}; {fix}")
        bad = next((pid for pid, r in v.items() if not (isinstance(r, list) and len(r) == 3)), None)
        if bad is not None:
            raise ValueError(f"{path}: {k} entry {bad} is not [xg, goals, shots]; {fix}")
    return P


def talent(df):
    """Talent-adjusted expectations per team, per game: what its shooters' finishing and its goalies' saving
    are worth above a league-average xG shot, from two prior seasons (pipeline/talent_prior.json) plus this
    season, shrunk toward average (goalies by KG shots, shooters by KF). Backtest 2021-22 to 2025-26: adding
    both to net xG raised its correlation with rest-of-season points by ~0.03 at every point of the season,
    and was thought to lift 'underrated team with the better xG' games from 55.9% to 60.7% wins. That tracker figure
    could not be reproduced: the leak-free rebuild (scripts/research/blend_backtest.py) gives 59.2% with talent and
    59.9% without it, so for the tracker the adjustment is roughly neutral."""
    P = load_talent_prior(); KG, KF = P["KG"], P["KF"]
    ne = df[df.ev.isin(UNB) & (df.opp_g == 1)]
    def est(col, prior, K, sign):
        cur = ne[ne[col].notna()].groupby(col).agg(x=("xg", "sum"), g=("goal", "sum"), n=("xg", "size"))
        out = {}
        for pid in set(cur.index.astype(int)) | set(int(k) for k in prior):
            px, pg_, pn = prior.get(str(pid), [0, 0, 0])
            cx, cg, cn = (cur.loc[pid].x, cur.loc[pid].g, cur.loc[pid].n) if pid in cur.index else (0, 0, 0)
            out[pid] = sign * ((cg + pg_) - (cx + px)) / (cn + pn + K)
        return out
    eg = est("goalie", P["goalies"], KG, -1)      # goals saved above expected per shot faced
    ef = est("shooter", P["shooters"], KF, 1)     # goals scored above expected per shot taken
    global TALENT_EG; TALENT_EG = eg
    gp = ne.groupby("team").game.nunique()
    gq = ne[ne.goalie.notna()].assign(e=lambda d: d.goalie.astype(int).map(eg).fillna(0)).groupby("opp").e.sum() / gp
    fq = ne[ne.shooter.notna()].assign(e=lambda d: d.shooter.astype(int).map(ef).fillna(0)).groupby("team").e.sum() / gp
    return gq.to_dict(), fq.to_dict()

def run(season, games_sched, goalie_rows, out, odds=None):
    df, toi, pens = parse(load_games(season))
    df = add_xg(df)
    T, G = metrics(df, toi, pens, goalie_rows)
    hist = hist_scale(T, G, df)
    logs = game_logs(df, games_sched, G)
    # penalty involvement: penalties drawn plus taken per 60 (backtest: both teams in the top third -> ~1.4 more
    # penalties than an average game; both in the bottom third -> ~1 fewer; no reliable change in total goals)
    hrs = toi.groupby("home").sec.sum().add(toi.groupby("away").sec.sum(), fill_value=0) / 3600
    inv = pens.groupby("taken").size().add(pens.groupby("drawn").size(), fill_value=0)
    for t in T: T[t]["pinv"] = round(float(inv.get(t, 0) / hrs[t]), 2)
    # all game states: xG for/against per game (both goalies in net, so empty-net shots excluded) and how much
    # of each team's offense comes from the power play
    u = df[df.ev.isin(UNB) & (df.opp_g == 1) & (df.own_g == 1)]
    pp = u[u.own_sk > u.opp_sk]
    xf, xa, ppx = u.groupby("team").xg.sum(), u.groupby("opp").xg.sum(), pp.groupby("team").xg.sum()
    gfn, ppg = u.groupby("team").goal.sum(), pp.groupby("team").goal.sum()
    for t in T:
        n = T[t]["gp"]
        T[t]["all"] = dict(xf=round(float(xf.get(t, 0) / n), 2), xa=round(float(xa.get(t, 0) / n), 2),
                           ppx=round(float(100 * ppx.get(t, 0) / xf.get(t, 1)), 1), ppg=round(float(100 * ppg.get(t, 0) / max(gfn.get(t, 0), 1)), 1))
    lg_ppx = round(float(100 * pp.xg.sum() / u.xg.sum()), 1)
    # luck: goals vs xG on shots at a goalie (empty net excluded), season and last 10 games.
    # Backtest (2023-24 to 2025-26): after 20 games only ~9% of a team's gap carries forward, ~40% by midseason;
    # when an under-achiever with the better xG differential met an over-achiever it won 56% of 434 games.
    ne = df[df.ev.isin(UNB) & (df.opp_g == 1)]
    pg = ne.groupby(["game", "team"]).agg(x=("xg", "sum"), g=("goal", "sum"))
    gd_ = df.groupby("game").date.first()
    for t in T:
        mine = sorted({g for g, tm in pg.index if tm == t} | set(ne[ne.opp == t].game.unique()), key=lambda g: (gd_.get(g), g))
        def tot(games):
            f = pg[pg.index.get_level_values(0).isin(games) & (pg.index.get_level_values(1) == t)]
            a_ = ne[ne.game.isin(games) & (ne.opp == t)]
            return float(f.g.sum()), float(f.x.sum()), float(a_.goal.sum()), float(a_.xg.sum())
        gf, xf, ga, xa = tot(mine); gf10, xf10, ga10, xa10 = tot(mine[-10:])
        T[t]["luck"] = dict(gp=len(mine), off=round(gf - xf, 1), dfn=round(xa - ga, 1), net=round(gf - xf + xa - ga, 1),
                            pg=round((gf - xf + xa - ga) / max(len(mine), 1), 2), l10=round(gf10 - xf10 + xa10 - ga10, 1),
                            gf=int(gf), xf=round(xf, 1), ga=int(ga), xa=round(xa, 1))
    gq, fq = talent(df)
    # strength of schedule, goalies faced: the talent-adjusted rating (goals saved above expected per shot) of the
    # goalie in net for each unblocked shot a team took, averaged, at a league-average shot volume per game.
    # Positive = the goalies it shot at were better than average, so its goals ran tougher than its xG.
    ne = df[df.ev.isin(UNB) & (df.opp_g == 1) & df.goalie.notna()].copy()
    ne["e"] = ne.goalie.astype(int).map(TALENT_EG).fillna(0)
    spg = len(ne) / max(ne.groupby("team").game.nunique().sum(), 1)
    gk = ((ne.groupby("team").e.mean() - ne.e.mean()) * spg).to_dict()   # 0 = the average goalie faced
    for t in T: T[t]["sos"]["gk"] = round(float(gk.get(t, 0.0)), 3)
    for tm, v in pct({tm: T[tm]["sos"]["gk"] for tm in T}, True).items(): T[tm]["sosp"]["gk"] = v
    for t in T:
        L = T[t]["luck"]; n = max(L["gp"], 1); G_, F_ = gq.get(t, 0.0), fq.get(t, 0.0)
        L.update(fin=round(F_, 3), sav=round(G_, 3), offA=round(L["off"] - F_ * n, 1), dfnA=round(L["dfn"] - G_ * n, 1),
                 pgA=round(L["pg"] - F_ - G_, 3), xdA=round((L["xf"] - L["xa"]) / n + F_ + G_, 3))
    for t in T: T[t]["log"] = logs.get(t)
    today = dt.date.today().isoformat()
    upcoming = [dict(id=g["id"], date=g["date"], a=g["away"], h=g["home"], start=g.get("start"), line=line((odds or {}).get(g["id"]))) for g in games_sched
                if g["date"] >= today and g["state"] not in ("OFF", "FINAL")]
    days = sorted({g["date"] for g in upcoming})[:3]
    # projected starters: model probabilities per team, games in date order; a later game for
    # the same team treats the likeliest earlier starter as having played
    try:
        smodel = json.load(open(os.path.join(HERE, "starter_model.json")))
        H = starters.history(CACHE, season)
        names = {g["id"]: g["name"] for g in G}
        import nhl_api
        def name_of(pid):
            if pid in names: return names[pid]
            try:
                o = nhl_api.cached(f"{nhl_api.WEB}/player/{pid}/landing", os.path.join(CACHE, "players", f"{pid}.json"),
                                   transform=lambda d: {"name": f"{d['firstName']['default']} {d['lastName']['default']}"})
                names[pid] = o["name"]
            except Exception:
                names[pid] = f"Goalie {pid}"
            return names[pid]
        for g in sorted([x for x in upcoming if x["date"] in days], key=lambda x: (x["date"], x.get("start") or "")):
            g["starters"] = {}
            for side, tm, home in (("a", g["a"], 0), ("h", g["h"], 1)):
                ht = H[H.team == tm]
                if not len(ht): continue
                cands = list(ht.iloc[-1].dressed)
                pr = starters.predict(smodel, starters.features(ht, g["date"], home, cands))
                g["starters"][side] = [dict(id=int(k), name=name_of(k), p=round(v, 3)) for k, v in sorted(pr.items(), key=lambda kv: -kv[1])]
                if pr:
                    top = max(pr, key=pr.get)
                    H = pd.concat([H, pd.DataFrame([dict(game=g["id"], date=g["date"], team=tm, opp=g["h"] if side == "a" else g["a"],
                                                         home=home, dressed=cands, starter=top, ga=3)])], ignore_index=True)
    except Exception as ex:
        print(f"  starter projections failed; continuing without ({ex})")
    data = dict(season=season, asof=str(df.date.max()), games_counted=int(df.game.nunique()),
                generated=dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
                hist=hist, teams=T, goalies=G, league=dict(ppx=lg_ppx, pace=round(float(np.mean([t["s"]["pace"] for t in T.values()])), 1), home_xg=round(float(100 * df[df.ev5 & (df.ishome == 1)].xg.sum() / df[df.ev5].xg.sum()), 1)), games=[g for g in upcoming if g["date"] in days])
    # sanity checks before publishing
    assert len(T) == 32, f"expected 32 teams, got {len(T)}"
    assert sum(t["gd"] for t in T.values()) == 0, "goal differential does not net to zero"
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp"; json.dump(data, open(tmp, "w"), separators=(",", ":")); os.replace(tmp, out)
    lg_ratio = df.goal[df.ev.isin(UNB) & (df.opp_g == 1)].sum() / df.xg.sum()
    print(f"  computed: {data['games_counted']} games through {data['asof']}, {len(G)} goalies, "
          f"{len(data['games'])} upcoming games; league goals/xG {lg_ratio:.3f}")


def _dist(ps):
    """Goal-count distribution from independent shot probabilities (Poisson-binomial)."""
    d = np.zeros(len(ps) + 1); d[0] = 1.0
    for p in ps:
        d[1:] = d[1:] * (1 - p) + d[:-1] * p; d[0] *= (1 - p)
    return d


def box_run(season, games_sched, goalie_rows, skater_rows, out):
    """Box scores for every finished game: xG by situation, shots, high danger, power play, goalies (saves
    above expected), top skaters by xG, a shot-by-shot xG timeline and post-game win expectancy (how often
    each team wins if the game's unblocked shots at a goalie are replayed with their xG; ties split 50/50)."""
    df, _, _ = parse(load_games(season)); df = add_xg(df)
    names = {int(r["playerId"]): r.get("skaterFullName") for r in skater_rows}
    names.update({int(r["playerId"]): r.get("goalieFullName") for r in goalie_rows})
    nm = lambda pid: names.get(int(pid)) or f"#{int(pid)}" if pid == pid and pid is not None else "Unknown"
    fin = {g["id"]: g for g in games_sched if g["state"] in ("OFF", "FINAL") and g.get("as") is not None}
    BOX = []
    for gid, d in df[df.game.isin(list(fin))].groupby("game"):
        g = fin[gid]; A, H = g["away"], g["home"]
        side = lambda t: "a" if t == A else "h"
        u = d[d.ev.isin(UNB)]; un = u[u.opp_g == 1]
        rec = dict(id=int(gid), date=g["date"], away=A, home=H, score=[g["as"], g["hs"]], lpt=g.get("lpt") or "REG")
        for t in (A, H):
            k = side(t); m, o = d[d.team == t], un[un.team == t]
            pp = o[o.own_sk > o.opp_sk]; e5 = o[o.ev5]
            rec[k] = dict(xg=round(float(o.xg.sum()), 2), xg5=round(float(e5.xg.sum()), 2),
                          sog=int(m.ev.isin(["shot-on-goal", "goal"]).sum()), att=len(m),
                          hd=int((o.xg >= 0.2).sum()), ppxg=round(float(pp.xg.sum()), 2), ppg=int(pp.goal.sum()),
                          xg5pct=None)
        tot5 = rec["a"]["xg5"] + rec["h"]["xg5"]
        for k in ("a", "h"): rec[k]["xg5pct"] = round(100 * rec[k]["xg5"] / tot5, 1) if tot5 else None
        pa, ph = _dist(un[un.team == A].xg.values), _dist(un[un.team == H].xg.values)
        M = np.outer(pa, ph); aw = float(np.tril(M, -1).sum()); tie = float(np.trace(M))
        rec["we"] = dict(a=round(100 * (aw + tie / 2), 1), h=round(100 * (1 - aw - tie / 2), 1))
        gl = []
        sg = d[d.ev.isin(["shot-on-goal", "goal"]) & d.goalie.notna()]
        for gk, r in sg.groupby("goalie"):
            x = un[un.goalie == gk]; ga = int(r.goal.sum())
            gl.append(dict(name=nm(gk), team=r.opp.iloc[0], sa=len(r), sv=len(r) - ga, ga=ga,
                           xga=round(float(x.xg.sum()), 2), gsax=round(float(x.xg.sum()) - ga, 2)))
        rec["goalies"] = sorted(gl, key=lambda x: (x["team"] != A, -x["sa"]))
        sk = u[u.shooter.notna()].groupby(["shooter", "team"]).agg(xg=("xg", "sum"), g=("goal", "sum"), n=("xg", "size")).reset_index()
        sk = sk.sort_values("xg", ascending=False).head(6)
        rec["top"] = [dict(name=nm(r.shooter), team=r.team, xg=round(float(r.xg), 2), g=int(r.g), sh=int(r.n)) for _, r in sk.iterrows()]
        rec["tl"] = [[int(r.t), 0 if r.team == A else 1, round(float(r.xg), 3), int(r.goal)] for _, r in un.sort_values("t").iterrows()]
        en = u[(u.opp_g == 0) & (u.goal == 1)]
        rec["goals"] = [dict(t=int(r.t), s=0 if r.team == A else 1, who=nm(r.shooter) if r.shooter == r.shooter else "",
                             st="EN" if r.opp_g == 0 else "PP" if r.own_sk > r.opp_sk else "SH" if r.own_sk < r.opp_sk else "")
                        for _, r in pd.concat([un[un.goal == 1], en]).sort_values("t").iterrows()]
        rec["end"] = int(max(3600, d.t.max()))
        BOX.append(rec)
    BOX.sort(key=lambda r: (r["date"], r["id"]))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(dict(season=str(season), games=BOX), open(out, "w"), separators=(",", ":"))
    print(f"  box scores: {len(BOX)} games")


def coach_games(season, df, games_sched, coaches):
    """One row per team-game: the two head coaches, the result, 5v5 and all-situation xG (goalie in net), and the
    5v5 xG share the two teams were expected to split, from each team's season 5v5 xG for/against per game and the
    league home edge. vs_exp = actual 5v5 xG share minus expected (points), so a strong team beating a weak one
    isn't credited to its coach."""
    fin = {g["id"]: g for g in games_sched if g["state"] in ("OFF", "FINAL") and g.get("as") is not None and g["id"] % 1000000 < 30000}
    u = df[df.ev.isin(UNB) & (df.opp_g == 1) & df.game.isin(list(fin))]
    e5 = u[u.ev5]
    x5 = e5.groupby(["game", "team"]).xg.sum(); xa = u.groupby(["game", "team"]).xg.sum()
    rows = []
    for gid, g in fin.items():
        a, h = g["away"], g["home"]; ca, ch = (coaches.get(str(gid)) or [None, None])
        rows.append(dict(season=season, game=gid, date=g["date"], a=a, h=h, ca=ca, ch=ch, sa=g["as"], sh=g["hs"], lpt=g.get("lpt") or "REG",
                         a5=float(x5.get((gid, a), 0)), h5=float(x5.get((gid, h), 0)), ax=float(xa.get((gid, a), 0)), hx=float(xa.get((gid, h), 0))))
    G = pd.DataFrame(rows)
    if G.empty: return []
    # season team 5v5 rates per game and the league home edge
    f = pd.concat([G[["a", "a5", "h5"]].rename(columns={"a": "t", "a5": "f", "h5": "x"}), G[["h", "h5", "a5"]].rename(columns={"h": "t", "h5": "f", "a5": "x"})])
    R = f.groupby("t").mean(); hs = G.h5.sum() / (G.h5.sum() + G.a5.sum()); hodds = hs / (1 - hs)
    out = []
    for _, r in G.iterrows():
        o = (R.f[r.h] * R.x[r.a]) / (R.f[r.a] * R.x[r.h]) * hodds; eh = 100 * o / (1 + o)
        tot = r.a5 + r.h5; ah = 100 * r.h5 / tot if tot > 0 else None
        for side in ("a", "h"):
            home = side == "h"; t, o_ = (r.h, r.a) if home else (r.a, r.h)
            gf, ga = (r.sh, r.sa) if home else (r.sa, r.sh)
            res = "W" if gf > ga else ("OTL" if r.lpt in ("OT", "SO") else "L")
            act = (ah if home else (100 - ah)) if ah is not None else None; exp = eh if home else 100 - eh
            out.append(dict(season=int(r.season), game=int(r.game), date=r.date, team=t, opp=o_, home=int(home),
                            coach=r.ch if home else r.ca, opp_coach=r.ca if home else r.ch, gf=int(gf), ga=int(ga), res=res, lpt=r.lpt,
                            xf5=round(r.h5 if home else r.a5, 3), xa5=round(r.a5 if home else r.h5, 3),
                            xf=round(r.hx if home else r.ax, 3), xa=round(r.ax if home else r.hx, 3),
                            share5=None if act is None else round(act, 2), exp5=round(exp, 2), vs_exp=None if act is None else round(act - exp, 2)))
    return out


def coach_run(season, games_sched, coaches, hist_csv, out_csv):
    df, _, _ = parse(load_games(season)); df = add_xg(df)
    cur = pd.DataFrame(coach_games(season, df, games_sched, coaches))
    hist = pd.read_csv(hist_csv) if os.path.exists(hist_csv) else pd.DataFrame()
    allg = pd.concat([hist[hist.season != season] if len(hist) else hist, cur], ignore_index=True)
    allg.to_csv(out_csv, index=False)
    print(f"  coach table: {len(cur)} team-games this season, {len(allg)} in all")
