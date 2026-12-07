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

## Deploying (not done yet)
`wrangler.jsonc` is ready but not connected. When expectedgino.com is registered: in Cloudflare go to
Workers & Pages → Create → import this GitHub repo. Every push to `main` deploys from then on.

Data: NHL public API (api-web.nhle.com, api.nhle.com). Review the NHL's terms before monetizing.

**Talent-adjusted xG.** The vs xG page, the game-page note and the private tracker add each team's shooter and
goalie track records to xG (`compute.talent`, priors in `pipeline/talent_prior.json`; goalies shrunk by 3,000
shots, shooters by 500). Each summer, after the xG model and the historical scale:
```
python scripts/research/talent_prior.py 20252026 20262027
```
