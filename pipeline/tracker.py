"""xG-gap tracker: log games where an underrated team (scoring/allowing goals worse than its xG says)
meets an overrated one, with the last pre-game DraftKings prices, then settle once the game is final.

Qualification uses only games finished before the game's date, so a backfilled row is decided the same
way a live one is. Net luck per game = (goals for - xG for) + (xG against - goals against), shots at a
goalie only. Bottom third of the league = underrated, top third = overrated.

Everything is talent-adjusted (compute.talent: shooter and goalie track records added to xG).
Only games where the underrated team also has the better talent-adjusted xG differential per game are logged
(backtest 2021-22 to 2025-26, scripts/research/blend_backtest.py, each season's talent prior built only from
its two prior seasons: it won 59.2% of 728 games). Tiers:
  Tier 1: underrated team at home with an edge >= 0.78 per game   (backtest 74.7% of 83)
  Tier 2: underrated team at home, smaller edge                    (62.7% of 276)
  Tier 3: underrated team on the road                              (53.1% of 369)
Every row tracks the underrated side: 1-unit moneyline bet and 1-unit puck-line bet at the logged prices.
"""
import csv, json, os, datetime as dt
import numpy as np
import compute

COLS = ["date", "game_id", "away", "home", "tier", "xg_edge", "under", "over", "under_net_pg", "over_net_pg",
        "under_xgd_pg", "over_xgd_pg", "under_ml", "over_ml", "under_pl", "under_pl_price", "line_asof",
        "status", "under_goals", "over_goals", "finish", "ml_result", "ml_units", "pl_result", "pl_units"]

def _units(price, won):
    if won is None: return 0.0
    if not won: return -1.0
    return round(price / 100 if price > 0 else 100 / -price, 3)

def _rates(df, before):
    """Per-team net luck and xG differential per game from games before `before` (ISO date)."""
    d = df[df.date < before]
    ne = d[d.ev.isin(compute.UNB) & (d.opp_g == 1)]
    gp = d.groupby("game").agg(t=("team", lambda s: set(s))).t   # teams per game via shots
    games_by_team = {}
    for g, ts in gp.items():
        for t in ts: games_by_team.setdefault(t, set()).add(g)
    o = ne.groupby("team").agg(g=("goal", "sum"), x=("xg", "sum"))
    a = ne.groupby("opp").agg(g=("goal", "sum"), x=("xg", "sum"))
    gq, fq = compute.talent(d)
    out = {}
    for t, gs in games_by_team.items():
        n = len(gs)
        if n < 10 or t not in o.index or t not in a.index: continue
        G_, F_ = gq.get(t, 0.0), fq.get(t, 0.0)
        out[t] = dict(net=((o.g[t] - o.x[t]) + (a.x[t] - a.g[t])) / n - F_ - G_, xgd=(o.x[t] - a.x[t]) / n + F_ + G_)
    return out

# Pre-game win probability (scripts/research/winprob_model.py, "Team xG + back-to-backs", fit on 5,720 games
# 2021-22 to 2025-26): logit = a + b * (home adj. xG diff/gm - away adj. xG diff/gm) + c * home B2B + d * away B2B
WP = dict(a=0.1237, b=0.7395, c=-0.3366, d=0.3419)

def winprob(df, games_sched, odds, start="2026-12-02"):
    """Model vs market for every game with a saved pre-game DraftKings line: model home win %, the line's no-vig
    home win %, and the result. Ratings use only games before the game's date, so old rows are made the same way
    as new ones."""
    sched = {g["id"]: g for g in games_sched}
    played = {}
    for g in games_sched:
        for t in (g["away"], g["home"]): played.setdefault(t, set()).add(g["date"])
    cache, rows = {}, []
    for gid, snap in odds.items():
        g = sched.get(int(gid))
        if not g or g["date"] < start: continue
        ln = compute.line(snap) or {}
        if "aml" not in ln or "hml" not in ln: continue
        if g["date"] not in cache: cache[g["date"]] = _rates(df, g["date"])
        R = cache[g["date"]]; a, h = g["away"], g["home"]
        if a not in R or h not in R: continue
        prev = (dt.date.fromisoformat(g["date"]) - dt.timedelta(days=1)).isoformat()
        hb, ab = int(prev in played.get(h, ())), int(prev in played.get(a, ()))
        z = WP["a"] + WP["b"] * (R[h]["xgd"] - R[a]["xgd"]) + WP["c"] * hb + WP["d"] * ab
        model = 100 / (1 + np.exp(-z))
        imp = lambda ml: 100 / (ml + 100) if ml > 0 else -ml / (-ml + 100)
        ia, ih = imp(ln["aml"]), imp(ln["hml"]); market = 100 * ih / (ia + ih)
        fin = g["state"] in ("OFF", "FINAL") and g.get("as") is not None
        rows.append(dict(date=g["date"], game=f"{a} at {h}", away=a, home=h, model=round(model, 1), market=round(market, 1),
                         diff=round(model - market, 1), aml=ln["aml"], hml=ln["hml"], home_b2b=bool(hb), away_b2b=bool(ab),
                         home_xgd=round(R[h]["xgd"], 2), away_xgd=round(R[a]["xgd"], 2), line_asof=ln.get("asof"),
                         status="final" if fin else "open", home_won=(g["hs"] > g["as"]) if fin else None,
                         score=(f"{g['as']}-{g['hs']}" + ("" if (g.get("lpt") or "REG") == "REG" else " " + g["lpt"])) if fin else None))
    return sorted(rows, key=lambda r: (r["date"], r["game"]))

def _line(snap):
    ln = compute.line(snap) or {}
    return ln

def run(df, games_sched, odds, path):
    rows = {}
    if os.path.exists(path):
        with open(path) as f:
            for r in csv.DictReader(f): rows[r["game_id"]] = r
    sched = {g["id"]: g for g in games_sched}
    now = dt.datetime.now(dt.timezone.utc)
    cache = {}
    for gid, snap in odds.items():
        g = sched.get(int(gid))
        if not g: continue
        r = rows.get(str(g["id"]))
        if r is None:
            if g["date"] not in cache: cache[g["date"]] = _rates(df, g["date"])
            R = cache[g["date"]]
            if len(R) < 30: continue
            v = sorted(x["net"] for x in R.values()); lo, hi = np.quantile(v, 1 / 3), np.quantile(v, 2 / 3)
            a, h = g["away"], g["home"]
            if a not in R or h not in R: continue
            tier = lambda t: "under" if R[t]["net"] <= lo else "over" if R[t]["net"] >= hi else None
            if {tier(a), tier(h)} != {"under", "over"}: continue
            un = a if tier(a) == "under" else h; ov = h if un == a else a
            edge = R[un]["xgd"] - R[ov]["xgd"]
            if edge <= 0: continue   # the overrated team has the better xG differential: not tracked
            r = dict(date=g["date"], game_id=str(g["id"]), away=a, home=h, under=un, over=ov, xg_edge=f"{edge:.2f}",
                     tier="1" if un == h and edge >= 0.78 else "2" if un == h else "3",
                     under_net_pg=f"{R[un]['net']:.2f}", over_net_pg=f"{R[ov]['net']:.2f}",
                     under_xgd_pg=f"{R[un]['xgd']:.2f}", over_xgd_pg=f"{R[ov]['xgd']:.2f}", status="open")
            rows[r["game_id"]] = r
        # prices: keep refreshing until the game starts (the odds cache only holds pre-game snapshots)
        if r.get("status") == "open":
            ln = _line(snap); side = "a" if r["under"] == g["away"] else "h"; other = "h" if side == "a" else "a"
            if side + "ml" in ln:
                r["under_ml"], r["over_ml"] = ln.get(side + "ml"), ln.get(other + "ml")
                if side + "pl" in ln: r["under_pl"], r["under_pl_price"] = ln[side + "pl"]
                r["line_asof"] = ln.get("asof")
        # settle
        if r.get("status") == "open" and g["state"] in ("OFF", "FINAL") and g.get("as") is not None and r.get("under_ml"):
            ug, og = (g["as"], g["hs"]) if r["under"] == g["away"] else (g["hs"], g["as"])
            won = ug > og
            r.update(status="final", under_goals=ug, over_goals=og, finish=g.get("lpt") or "REG",
                     ml_result="W" if won else "L", ml_units=_units(int(r["under_ml"]), won))
            if r.get("under_pl"):
                spread = float(str(r["under_pl"]).replace("+", "")); cover = (ug - og) + spread > 0
                r.update(pl_result="W" if cover else "L", pl_units=_units(int(r["under_pl_price"]), cover))
    out = sorted(rows.values(), key=lambda r: (r["date"], r["game_id"]))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore"); w.writeheader(); w.writerows(out)
    summary(out)
    return out

def summary(rows):
    done = [r for r in rows if r.get("status") == "final"]
    print(f"  xG-gap tracker: {len(rows)} logged, {len(done)} settled")
    for t in ("1", "2", "3"):
        d = [r for r in done if r["tier"] == t]
        if not d: continue
        ml = sum(float(r["ml_units"]) for r in d); pl = [r for r in d if r.get("pl_units") not in (None, "")]
        w = sum(r["ml_result"] == "W" for r in d)
        print(f"    tier {t}: {w}-{len(d) - w} on the underrated side, moneyline {ml:+.2f}u (ROI {100 * ml / len(d):+.1f}%)"
              + (f", puck line {sum(float(r['pl_units']) for r in pl):+.2f}u over {len(pl)}" if pl else ""))

if __name__ == "__main__":
    # python pipeline/tracker.py <season-start-year> <out.json>   (rebuilds the whole log from the repo's data)
    import sys
    sys.path.insert(0, os.path.dirname(__file__))
    import fetch
    y = int(sys.argv[1]); season = int(f"{y}{y+1}"); out = sys.argv[2]
    games = fetch.schedule(season, dt.date.today()); odds = fetch.odds(season)
    df, _, _ = compute.parse(compute.load_games(season)); df = compute.add_xg(df)
    tmp = out + ".csv"
    if os.path.exists(tmp): os.remove(tmp)
    rows = run(df, games, odds, tmp); os.remove(tmp)
    num = lambda v: None if v in (None, "") else float(v)
    BACKTEST = {"1": 74.7, "2": 62.7, "3": 53.1}   # underrated-side win % by tier, talent-adjusted, 2021-22 to 2025-26 (blend_backtest.py)
    imp = lambda ml: None if ml is None else (100 / (ml + 100) if ml > 0 else -ml / (-ml + 100))
    def call(r):
        """Fair (no-vig) implied win % from both moneylines vs the tier's backtest win %. Play if the backtest beats it by 3+ points."""
        u, o = imp(num(r.get("under_ml"))), imp(num(r.get("over_ml")))
        if u is None or o is None: return None, None, None
        fair = 100 * u / (u + o); bt = BACKTEST[r["tier"]]; edge = bt - fair
        return round(fair, 1), round(edge, 1), "Play" if edge >= 3 else "Pass"
    clean = [dict(date=r["date"], game=f"{r['away']} at {r['home']}", tier=int(r["tier"]), xg_edge=num(r["xg_edge"]), home=r["under"] == r["home"], side=r["under"], against=r["over"],
                  side_net_pg=num(r["under_net_pg"]), against_net_pg=num(r["over_net_pg"]),
                  side_xgd_pg=num(r["under_xgd_pg"]), against_xgd_pg=num(r["over_xgd_pg"]),
                  ml=num(r.get("under_ml")), backtest=BACKTEST[r["tier"]], fair=call(r)[0], edge=call(r)[1], call=call(r)[2], pl=r.get("under_pl") or None, pl_price=num(r.get("under_pl_price")),
                  status=r["status"], score=(f"{r['under_goals']}-{r['over_goals']}" + ("" if r.get("finish") in (None, "", "REG") else " " + r["finish"])) if r["status"] == "final" else None,
                  ml_result=r.get("ml_result") or None, ml_units=num(r.get("ml_units")),
                  pl_result=r.get("pl_result") or None, pl_units=num(r.get("pl_units")), line_asof=r.get("line_asof"))
             for r in rows]
    P = compute.load_talent_prior()   # already checked by compute.talent(); re-read here to describe it
    talent_note = (f"On: goalie and shooter talent from {len(P['goalies'])} goalies and {len(P['shooters'])} shooters"
                   + (f" (prior seasons {', '.join(map(str, P['seasons']))})" if P.get("seasons") else "")
                   + f", shrunk by {P['KG']:,} shots (goalies) and {P['KF']:,} (shooters)")
    meta = [dict(label="tracker.py", value=open(__file__).read(), type="code", lang="python"),
            dict(label="Talent adjustment", value=talent_note),
            dict(label="Prices", value="DraftKings via the NHL partner feed, last pre-game snapshot"),
            dict(label="Built", value=dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"))]
    json.dump(dict(rows=clean, meta=meta), open(out, "w"))
    print(f"wrote {out}: {len(clean)} rows")
    # win probability vs the market, written beside it (…/winprob.json)
    wp = winprob(df, games, odds); wout = os.path.join(os.path.dirname(os.path.abspath(out)), "winprob.json")
    wmeta = [dict(label="Model", value=f"Home win % = 1 / (1 + e^-({WP['a']} + {WP['b']} x adj. xG diff gap + ({WP['c']}) x home back-to-back + {WP['d']} x away back-to-back)); "
                  "fit on 5,720 games 2021-22 to 2025-26 (scripts/research/winprob_model.py)"),
             dict(label="Market", value="DraftKings moneylines via the NHL partner feed, last pre-game snapshot, margin removed"),
             dict(label="Built", value=dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"))]
    json.dump(dict(rows=wp, meta=wmeta), open(wout, "w"))
    done = [r for r in wp if r["status"] == "final"]
    if done:
        y = np.array([r["home_won"] for r in done], float)
        for k in ("model", "market"):
            p = np.clip(np.array([r[k] for r in done]) / 100, 1e-6, 1 - 1e-6)
            print(f"  {k}: log loss {-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean():.4f}, Brier {((p - y) ** 2).mean():.4f}, picks right {100 * ((p > .5) == y).mean():.1f}%")
    print(f"wrote {wout}: {len(wp)} games, {len(done)} settled")
