"""Goalie start probabilities. Who started each game comes from play-by-play (the goalie in net
for the first shot each team faced); dressed goalies come from the game roster."""
import glob, gzip, json, math, os, datetime as dt
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = {"shot-on-goal", "goal", "missed-shot"}
FEATS = ["share10", "share_season", "started_prev", "b2b", "b2b_x_prev", "rest", "bad_last", "home", "starts_streak"]

def history(cache, season):
    """One row per team-game: date, team, opponent, home flag, dressed goalies, starter, goals against."""
    rows = []
    for fn in sorted(glob.glob(os.path.join(cache, "pbp", str(season), "*.json.gz"))):
        g = json.load(gzip.open(fn, "rt"))
        pteam = {p: t for p, t, _ in g["roster"]}
        ab = {g["homeId"]: g["home"], g["awayId"]: g["away"]}
        dressed = {g["home"]: [p for p, t, pc in g["roster"] if pc == "G" and t == g["homeId"]],
                   g["away"]: [p for p, t, pc in g["roster"] if pc == "G" and t == g["awayId"]]}
        first, ga = {}, {g["home"]: 0, g["away"]: 0}
        for p in g["plays"]:
            if p["ptype"] == "SO": break
            if p["e"] not in SHOTS: continue
            d = p["d"]; sh = d.get("shootingPlayerId") or d.get("scoringPlayerId")
            st = ab.get(pteam.get(sh, d.get("eventOwnerTeamId")))
            if st is None: continue
            dt_ = g["away"] if st == g["home"] else g["home"]
            gid = d.get("goalieInNetId")
            if gid and dt_ not in first: first[dt_] = gid
            if p["e"] == "goal": ga[dt_] += 1
        for tm, home in ((g["home"], 1), (g["away"], 0)):
            rows.append(dict(game=g["id"], date=g["date"], team=tm, opp=g["away"] if home else g["home"], home=home,
                             dressed=dressed[tm], starter=first.get(tm), ga=ga[tm]))
    return pd.DataFrame(rows).sort_values(["team", "date", "game"]).reset_index(drop=True)

def features(hist_team, date, home, candidates):
    """Features for each candidate goalie for a team's game on `date`, from that team's earlier games."""
    past = hist_team[hist_team.date < date]
    last = past.iloc[-1] if len(past) else None
    b2b = int(last is not None and (dt.date.fromisoformat(date) - dt.date.fromisoformat(last.date)).days == 1)
    rec = past.tail(10)
    out = []
    for c in candidates:
        starts = past[past.starter == c]
        streak = 0
        for s in reversed(past.starter.tolist()):
            if s == c: streak += 1
            else: break
        lastst = starts.iloc[-1] if len(starts) else None
        rest = (dt.date.fromisoformat(date) - dt.date.fromisoformat(lastst.date)).days if lastst is not None else 30
        prev = int(last is not None and last.starter == c)
        out.append(dict(goalie=c,
                        share10=(rec.starter == c).mean() if len(rec) else 0.5,
                        share_season=(len(starts) + 1) / (len(past) + 2),
                        started_prev=prev, b2b=b2b, b2b_x_prev=b2b * prev,
                        rest=min(rest, 15) / 15, bad_last=int(lastst is not None and lastst.ga >= 5),
                        home=home, starts_streak=min(streak, 10) / 10))
    return out

def predict(model, feats):
    """Softmax over a team's candidates using the logistic score of each."""
    if not feats: return {}
    z = np.array([model["intercept"] + sum(model["coef"][k] * f[k] for k in FEATS) for f in feats]) / model.get("temp", 1.0)
    p = np.exp(z - z.max()); p = p / p.sum()
    return {f["goalie"]: float(q) for f, q in zip(feats, p)}
