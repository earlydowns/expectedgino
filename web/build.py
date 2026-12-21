"""Render static pages into site/ from web/template.html and site/data/nhl.json.
Template-only changes: run this alone and push; no data refresh needed."""
import json, os, html, shutil
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "site")
NAMES = {"ANA":"Anaheim Ducks","BOS":"Boston Bruins","BUF":"Buffalo Sabres","CAR":"Carolina Hurricanes","CBJ":"Columbus Blue Jackets","CGY":"Calgary Flames","CHI":"Chicago Blackhawks","COL":"Colorado Avalanche","DAL":"Dallas Stars","DET":"Detroit Red Wings","EDM":"Edmonton Oilers","FLA":"Florida Panthers","LAK":"Los Angeles Kings","MIN":"Minnesota Wild","MTL":"Montreal Canadiens","NJD":"New Jersey Devils","NSH":"Nashville Predators","NYI":"New York Islanders","NYR":"New York Rangers","OTT":"Ottawa Senators","PHI":"Philadelphia Flyers","PIT":"Pittsburgh Penguins","SEA":"Seattle Kraken","SJS":"San Jose Sharks","STL":"St. Louis Blues","TBL":"Tampa Bay Lightning","TOR":"Toronto Maple Leafs","UTA":"Utah Mammoth","VAN":"Vancouver Canucks","VGK":"Vegas Golden Knights","WPG":"Winnipeg Jets","WSH":"Washington Capitals"}
tpl = open(os.path.join(ROOT, "web", "template.html")).read()
data = json.load(open(os.path.join(SITE, "data", "nhl.json")))
ver = data["generated"].replace(":", "").replace("-", "")
def page(path, title, desc, preset=""):
    out = tpl.replace("__TITLE__", html.escape(title)).replace("__DESC__", html.escape(desc)) \
             .replace("__VER__", ver).replace("<body__PRESET__>", f"<body{preset}>")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write(out)
# static files (favicons, manifest) are copied as-is
STATIC = os.path.join(ROOT, "web", "static")
for fn in os.listdir(STATIC):
    shutil.copy2(os.path.join(STATIC, fn), os.path.join(SITE, fn))
# clear old game pages, then rebuild
shutil.rmtree(os.path.join(SITE, "games"), ignore_errors=True)
shutil.rmtree(os.path.join(SITE, "teams"), ignore_errors=True)
shutil.rmtree(os.path.join(SITE, "coaches"), ignore_errors=True)
page(os.path.join(SITE, "index.html"), "Expected Gino | NHL matchup radars",
     "Expected Gino: every NHL matchup as attack-vs-defense radars, built on our own expected-goals model.")
page(os.path.join(SITE, "mismatches", "index.html"), "Biggest xG mismatches | Expected Gino",
     "The most lopsided NHL matchups each day by expected goals: overall, attack and defense edges.", ' data-view="mm"')
page(os.path.join(SITE, "luck", "index.html"), "Underrated and overrated by xG | Expected Gino",
     "Which NHL teams are scoring or allowing more, or fewer, goals than their expected goals say they should. Updated daily.", ' data-view="lk"')
for g in data["games"]:
    slug = f"{g['date']}-{g['a'].lower()}-at-{g['h'].lower()}"
    page(os.path.join(SITE, "games", slug, "index.html"),
         f"{NAMES[g['a']]} at {NAMES[g['h']]} ({g['date']}) | Expected Gino",
         f"{g['a']} at {g['h']} on {g['date']}: expected goals, special teams and goaltending matchups.",
         f' data-a="{g["a"]}" data-h="{g["h"]}"')
import sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pages
nteams, nbox = pages.build(SITE, tpl, data, NAMES, {f"{g['date']}-{g['a'].lower()}-at-{g['h'].lower()}" for g in data["games"]})
nf = tpl.split("<body__PRESET__>")[0].replace("__TITLE__", "Page not found | Expected Gino").replace("__DESC__", "")
open(os.path.join(SITE, "404.html"), "w").write(nf + '<body style="padding:48px;font-family:Barlow,sans-serif"><h1>Page not found</h1><p><a href="/">Back to Expected Gino</a></p></body></html>')
print(f"  built: index, mismatches, luck, {len(data['games'])} game previews, {nbox} box scores, {nteams} team pages + index, 404")
