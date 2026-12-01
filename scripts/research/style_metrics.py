"""Team style/tempo metrics at 5v5 and their stability (odd vs even games)."""
import os, sys, numpy as np, pandas as pd
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import compute
from feats import build
def season_frame(s, cache):
    compute.CACHE = cache
    df, toi, _ = compute.parse(compute.load_games(s)); df = compute.add_xg(df); df["season"] = s
    df["rush"] = build(df).rush.values
    t = toi[toi.sit == "1551"]
    return df[df.ev5], t
def style(e, t, games=None):
    if games is not None: e = e[e.game.isin(games)]; t = t[t.game.isin(games)]
    sec = t.groupby("home").sec.sum().add(t.groupby("away").sec.sum(), fill_value=0)
    unb = e[e.ev.isin(compute.UNB)]
    out = {}
    for tm in sec.index:
        f, a = e[e.team == tm], e[e.opp == tm]; uf, ua = unb[unb.team == tm], unb[unb.opp == tm]
        m = sec[tm] / 3600
        out[tm] = dict(pace=(len(f) + len(a)) / m,                       # total shot attempts per 60 (both teams)
                       xpace=(uf.xg.sum() + ua.xg.sum()) / m,           # total xG per 60 (both teams)
                       qual_for=uf.xg.mean(), qual_against=ua.xg.mean(),# xG per unblocked attempt
                       rush_for=uf.xg[uf.rush == 1].sum() / uf.xg.sum(),
                       rush_against=ua.xg[ua.rush == 1].sum() / ua.xg.sum())
    return pd.DataFrame(out).T
if __name__ == "__main__":
    H = os.path.join(ROOT, "cache", "history"); rows = []
    for s in [20222023, 20232024, 20242025, 20252026]:
        e, t = season_frame(s, H)
        g = sorted(e.game.unique()); A = style(e, t, set(g[0::2])); B = style(e, t, set(g[1::2]))
        rows.append((A, B))
    A = pd.concat([r[0] for r in rows]); B = pd.concat([r[1] for r in rows])
    print("Stability, odd vs even games (r, 128 team-seasons):")
    for c in A.columns: print(f"  {c:13s} {np.corrcoef(A[c], B[c])[0,1]:+.2f}")
    e, t = season_frame(20262027, os.path.join(ROOT, "cache"))
    S = style(e, t).sort_values("pace")
    print("\n2026-27 so far, lowest and highest pace:"); print(S.round(3).iloc[list(range(4)) + list(range(-4, 0))].to_string())
