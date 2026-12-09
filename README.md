# Expected Gino

"Gino" is hockey slang for a goal, so Expected Gino is expected goals (xG), the metric the site is built on.
Planned home: expectedgino.com (not deployed yet).

Static NHL matchup site built on the Early Downs pipeline pattern: every NHL matchup
as attack-vs-defense radars, using our own expected-goals (xG) model from the NHL's public play-by-play.

## Layout
| Folder | What it holds |
|---|---|
| `pipeline/` | Python: pull NHL data → compute team and goalie metrics → `site/data/nhl.json`. Also the frozen model files `xg_model.json` and `sv_weights.json`. |
| `web/` | `template.html` (one HTML/JS page) and `build.py`, which writes `site/index.html`, one page per upcoming game, and `404.html`. |
| `scripts/` | `refresh.sh` runs the whole chain. `research/research.py` retrains the model and reruns the backtest. |
| `cache/` | Cached API responses, committed. Finished games and finished schedule weeks are never pulled again. `cache/history/` (training seasons) is git-ignored. |
| `site/` | The built static site, committed. Cloudflare will serve this folder once connected. |

## Refresh
`bash scripts/refresh.sh 2026` (season start year). GitHub Actions runs it at 4:17 AM, 11:47 AM and 4:23 PM Central,
plus on demand from the Actions tab (**Run workflow**). It commits `site/` and `cache/` only when something changed.

Fail-soft: if the NHL API is down, stale cached copies are used. If the pipeline fails outright, the last published
`nhl.json` is kept and the pages are rebuilt from it, so the site never goes blank.

## Scheduling
GitHub's built-in scheduler delays or skips runs, so the Cloudflare Worker (`worker/index.js`) triggers the
refresh on Cloudflare's cron at the same three times, using the Worker secret `GITHUB_TOKEN`. That's a
fine-grained token for this repo only, with Actions: Read and write. The GitHub schedule stays on as a backup;
duplicate runs are harmless (one at a time, and nothing is committed when nothing changed).

## API budget
The NHL API needs no key and publishes no limit. A typical run makes about 15–25 calls (open schedule weeks, last night's
finals of about 8–16 games, one goalie summary), which is under 2,500 calls a month at 3 runs a day. Every run logs
`calls made / cache hits / failed`. A full-season backfill is about 1,312 game calls plus about 30 schedule calls, once.

## Template-only changes
Edit `web/template.html`, run `python web/build.py`, then commit and push. Don't trigger a data refresh just to publish.

## Model maintenance (offseason)
```
pip install -r scripts/research/requirements.txt
python scripts/research/research.py 2023 2024 2025 --test 2026 --write
```
This retrains the logistic-regression xG model on the given seasons, tests it on the held-out season, refits the
score-and-venue weights and reruns the backtest. Current model: trained 2022-23 to 2024-25, tested on 2025-26
(AUC 0.748). Backtest: after 25 games, adjusted xG share predicts rest-of-season goal share at r = 0.67, against 0.59 for goal share.

**Historical radar scale.** The radar defaults to percentiles against the last three completed seasons at the same
number of games played (`pipeline/hist_ref.json`, built from local `cache/history`). Each summer, roll the window
forward (after retraining, since the values depend on the xG model):
```
python scripts/research/hist_reference.py 20242025 20252026 20262027
```
Takes about 4 minutes. If the file is missing, the site falls back to this-season percentiles and hides the toggle.
The goaltending spoke always ranks among this season's goalies.

## Deploying
Cloudflare Workers Builds is connected to this repo (`wrangler.jsonc`). Every push to `main` deploys the site.
Pull requests get a preview build and link (the `previews` block in `wrangler.jsonc`; previews have no crons).

Data: NHL public API (api-web.nhle.com, api.nhle.com). Review the NHL's terms before monetizing.

**Talent-adjusted xG.** The vs xG page, the game-page note and the private tracker add each team's shooter and
goalie track records to xG (`compute.talent`; goalies shrunk by 3,000 shots, shooters by 500). The track records
for the two most recent completed seasons are stored per season in `pipeline/talent_prior.json`; this season's
shots are added on every run. On the first refresh of a new season the pipeline rolls the file forward by itself:
it adds the season just finished from the repo's `cache/pbp/` and drops the oldest (`compute.roll_talent_prior`).
A missing, malformed or out-of-date prior stops the run with an error instead of silently using unadjusted xG.

## Maintenance
Everything that keeps the site and the tracker current, in one place.

**Automated (nothing to do)**
| What | When | How |
|---|---|---|
| Data refresh and site rebuild | 4:17 AM, 11:47 AM, 4:23 PM Central | Cloudflare Worker cron dispatches `refresh.yml` (GitHub's own schedule is the backup); commits `site/`, `cache/`, `pipeline/talent_prior.json` |
| Deploy | Every push to `main` | Cloudflare Workers Builds; PRs get a preview |
| Talent prior roll-forward | First refresh of a new season | `compute.roll_talent_prior`, committed by the refresh workflow |
| Private xG-gap tracker page | Scheduled task outside this repo | Runs `pipeline/tracker.py <season-start-year>` on a fresh clone |

**Manual, once a year (in this order)**
1. *Summer, optional: retrain the xG model* (`research.py`, see Model maintenance). Needs local `cache/history`.
2. *Only if you retrained:* rebuild the historical radar scale (`hist_reference.py`), then the talent prior for the
   two latest completed seasons, e.g. `python scripts/research/talent_prior.py 20252026 20262027`. Both depend on
   the xG model. Without a retrain, skip this: the roll-forward handles the talent prior.
3. *Before the new season's first game:* change the season start year from `2026` to `2027` in
   `.github/workflows/refresh.yml` (`bash scripts/refresh.sh 2026`) and in the tracker's scheduled task
   (`tracker.py 2026`). The first refresh after that rolls the talent prior forward.

**If something breaks**
- Pipeline error (including a talent prior problem): `refresh.sh` keeps the last published `nhl.json`, rebuilds the
  pages from it and puts a yellow "NHL refresh failed" warning on the GitHub Actions run. Read the step log.
- Roll-forward refuses an incomplete season (`cache/pbp/<season>` holds fewer games than a full regular season): run
  `python pipeline/run.py <last-season-start-year>` once to pull the missing games, or rebuild with `talent_prior.py`.
- The private tracker's scheduled task stops and reports instead of updating the page when `tracker.py` fails.
