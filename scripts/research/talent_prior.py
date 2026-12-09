"""Track records behind the talent-adjusted xG: each goalie's and shooter's expected goals and goals in each of the
two most recent completed seasons (shots at a goalie; empty net excluded), stored per season. compute.talent()
adds this season's shots and shrinks toward average: goalies by 3,000 shots, shooters by 500 (chosen in the
2021-22 to 2025-26 backtest; see README).

The pipeline rolls the prior forward by itself on the first refresh of a new season (compute.roll_talent_prior),
so this script is only needed to rebuild every season from scratch, e.g. after retraining the xG model:
    python scripts/research/talent_prior.py 20252026 20262027
Each season is read from cache/history/pbp/<season> if present, otherwise from the repo's cache/pbp/<season>.
Writes pipeline/talent_prior.json.
"""
import os, sys, json
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import compute

HIST = os.path.join(ROOT, "cache", "history")
SEASONS = [int(s) for s in sys.argv[1:]] or [20242025, 20252026]
blocks = {}
for s in SEASONS:
    root = next((r for r in (HIST, os.path.join(ROOT, "cache")) if os.path.isdir(os.path.join(r, "pbp", str(s)))), None)
    if root is None:
        sys.exit(f"no play-by-play for {s} in cache/history/pbp or cache/pbp")
    df, _, _ = compute.parse(compute._load_from(root, s)); df = compute.add_xg(df)
    blocks[str(s)] = compute.prior_block(df)
    print(f"  {s}: {df.game.nunique()} games from {os.path.relpath(root, ROOT)}, "
          f"{len(blocks[str(s)]['goalies'])} goalies, {len(blocks[str(s)]['shooters'])} shooters")
compute._write_prior(dict(KG=3000, KF=500, seasons=blocks), compute.TALENT_PRIOR)
P = compute.load_talent_prior()
print(f"wrote pipeline/talent_prior.json: {len(P['goalies'])} goalies, {len(P['shooters'])} shooters")
