"""Static team pages (/teams/, /teams/{abbr}/) and box score pages for finished games (/games/{slug}/).
Rendered in Python from site/data/nhl.json and site/data/box.json, so they work without JavaScript and
are readable by search engines. Called from web/build.py."""
import html, json, os, datetime as dt

E = html.escape
MINUS = "−"


def sgn(v, d=2):
    s = f"{abs(v):.{d}f}"
    return ("+" if v > 0 else MINUS if v < 0 else "") + s


def num(v, d=2):
    return f"{v:.{d}f}".replace("-", MINUS)


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def ranks(vals, high_good=True):
    """vals: {team: value} -> {team: rank} with 1 = best (ties share the better rank)."""
    order = sorted(vals.values(), reverse=high_good)
    return {t: order.index(v) + 1 for t, v in vals.items()}


def clock(t):
    if t >= 3600:
        p, s = "OT", t - 3600
    else:
        p, s = f"P{t // 1200 + 1}", t % 1200
    return f"{p} {s // 60}:{s % 60:02d}"


def slug(date, a, h):
    return f"{date}-{a.lower()}-at-{h.lower()}"


def nice_date(d, wd=True):
    x = dt.date.fromisoformat(d)
    return x.strftime(("%a, " if wd else "") + "%b ") + str(x.day)


CSS = """<style>
.pg{max-width:1040px}
.crumbs{font-size:14px;color:var(--mute);margin:0 0 4px}.crumbs a{color:inherit}
.pg h1{font-size:clamp(30px,4.6vw,44px);margin:0 0 10px}
.pg h2{font-size:24px;margin:30px 0 8px;padding-right:0}
.lede{margin:0;padding-left:20px}.lede li{margin:3px 0}
.tbl{overflow-x:auto;margin:6px 0 4px}
.tbl table{width:100%;border-collapse:collapse;font-size:15px;font-variant-numeric:tabular-nums}
.tbl th,.tbl td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
.tbl th{font:600 13px Barlow,sans-serif;color:var(--mute);text-transform:uppercase;letter-spacing:.04em}
.tbl th:first-child,.tbl td:first-child,.tbl .l{text-align:left;white-space:normal}
.tbl td small{display:inline-block;min-width:3.2em;margin-left:6px;color:var(--mute);font-size:12.5px}
.tbl tbody tr:hover{background:color-mix(in srgb,var(--line) 45%,transparent)}
.tbl a{color:inherit;text-decoration-color:var(--mute);text-underline-offset:3px}
.tbl .w{font-weight:600}
.tbl th.sort{cursor:pointer}.tbl th.sort:hover{color:var(--ink)}.tbl th[aria-sort]{color:var(--ink)}
.r1{background:color-mix(in srgb,#2e9e6a 22%,transparent)}.r2{background:color-mix(in srgb,#2e9e6a 10%,transparent)}
.r4{background:color-mix(in srgb,#d0473c 10%,transparent)}.r5{background:color-mix(in srgb,#d0473c 22%,transparent)}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:7px;vertical-align:0}
.wexp{margin:14px 0 4px}.wexp p{margin:0 0 6px;font-size:17px}
.bar{display:flex;height:14px;border-radius:7px;overflow:hidden;gap:2px;max-width:640px}
.bar span{display:block}
.chart{position:relative;max-width:820px;overflow-x:auto}.chart svg{width:100%;min-width:600px;height:auto;display:block}
.chart .xtip{position:absolute;pointer-events:none;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:6px 9px;font-size:13px;box-shadow:0 4px 14px #0003;white-space:nowrap}
.legend{display:flex;gap:18px;font-size:14px;margin:4px 0 8px;color:var(--ink)}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:0 28px}
.pg .note{margin:8px 0 0}
</style>"""


def header(nav):
    cur = lambda k: ' aria-current="page"' if k == nav else ""
    return f"""<header class="band"><div class="wrap">
<div class="top"><a class="brand" href="/" aria-label="Expected Gino home"><span><span class="bx">x</span>Gino</span> <span class="bfull">Expected Gino</span></a></div>
<div class="navrow"><nav class="nav" aria-label="Sections"><a href="/"{cur('g')}>Games</a><a href="/mismatches/">Mismatches</a><a href="/luck/">vs xG</a><a href="/teams/"{cur('t')}>Teams</a></nav><a class="follow" href="https://x.com/expectedgino" rel="me noopener" target="_blank"><svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path fill="currentColor" d="M18.9 2H22l-6.8 7.8L23 22h-6.2l-4.8-6.3L6.4 22H3.3l7.3-8.3L1 2h6.3l4.4 5.8L18.9 2Zm-1.1 18.1h1.7L6.3 3.8H4.5l13.3 16.3Z"/></svg>Follow <b>@expectedgino</b></a></div>
</div></header>"""


FOOT = """<p class="note">Data: NHL public play-by-play. Expected goals and all derived rates are this site's own model. Information only, not betting advice.</p>
<p class="note">Follow <a href="https://x.com/expectedgino">@expectedgino</a> on X for daily matchup radars.</p>"""

SORT_JS = """<script>
document.querySelectorAll("table[data-sort]").forEach(tb=>{const hs=[...tb.tHead.rows[0].cells];hs.forEach((th,i)=>{if(!th.classList.contains("sort"))return;th.tabIndex=0;const go=()=>{const asc=th.getAttribute("aria-sort")==="descending";hs.forEach(h=>h.removeAttribute("aria-sort"));th.setAttribute("aria-sort",asc?"ascending":"descending");const rows=[...tb.tBodies[0].rows];rows.sort((a,b)=>{const x=parseFloat(a.cells[i].dataset.v),y=parseFloat(b.cells[i].dataset.v);return asc?x-y:y-x});rows.forEach(r=>tb.tBodies[0].appendChild(r))};th.onclick=go;th.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();go()}}})});
</script>"""


def shell(head, title, desc, nav, body, canon, extra=""):
    h = head.replace("__TITLE__", E(title)).replace("__DESC__", E(desc))
    h = h.replace("</head>", f'<link rel="canonical" href="https://expectedgino.com{canon}">{CSS}</head>')
    return f"{h}<body>{header(nav)}<main class=\"band\"><div class=\"wrap pg\">{body}{FOOT}</div></main>{extra}</body></html>"


def tier(rank, n=32):
    """Rank to a 5-step green/red shade (top fifth to bottom fifth)."""
    q = (rank - 1) / n
    return "r1" if q < .2 else "r2" if q < .4 else "" if q < .6 else "r4" if q < .8 else "r5"


def records(box):
    R = {}
    for g in box:
        a, h = g["away"], g["home"]; sa, sh = g["score"]
        for t, gf, ga in ((a, sa, sh), (h, sh, sa)):
            r = R.setdefault(t, dict(w=0, l=0, otl=0, gf=0, ga=0, gp=0))
            r["gp"] += 1; r["gf"] += gf; r["ga"] += ga
            if gf > ga: r["w"] += 1
            elif g["lpt"] in ("OT", "SO"): r["otl"] += 1
            else: r["l"] += 1
    for r in R.values():
        r["pts"] = 2 * r["w"] + r["otl"]; r["ptspct"] = r["pts"] / (2 * r["gp"]) if r["gp"] else 0
    return R


STATS = [  # label, attack getter, defense getter, decimals, attack high good?, defense high good?, note
    ("Goals per game", lambda T: T["luck"]["gf"] / T["luck"]["gp"], lambda T: T["luck"]["ga"] / T["luck"]["gp"], 2, True, False, "empty net excluded"),
    ("Expected goals per game", lambda T: T["all"]["xf"], lambda T: T["all"]["xa"], 2, True, False, "all situations"),
    ("5v5 expected goals per 60", lambda T: T["o"]["qual"], lambda T: T["d"]["qual"], 2, True, False, "score and venue adjusted"),
    ("5v5 shot attempts per 60", lambda T: T["o"]["vol"], lambda T: T["d"]["vol"], 1, True, False, ""),
    ("5v5 xG per unblocked shot", lambda T: T["s"]["selF"], lambda T: T["s"]["selA"], 3, True, False, "shot quality"),
    ("5v5 high-danger xG per 60", lambda T: T["o"]["hd"], lambda T: T["d"]["hd"], 2, True, False, "shots of 20%+ to score"),
    ("5v5 rebound xG per 60", lambda T: T["o"]["reb"], lambda T: T["d"]["reb"], 2, True, False, ""),
    ("Special teams xG per 60", lambda T: T["o"]["st"], lambda T: T["d"]["st"], 2, True, False, "power play / penalty kill"),
    ("Goals vs expected per game", lambda T: T["luck"]["off"] / T["luck"]["gp"], lambda T: T["luck"]["dfn"] / T["luck"]["gp"], 2, True, True, "finishing / goaltending"),
    ("Penalties per 60", lambda T: T["o"]["pen"], lambda T: T["d"]["pen"], 2, True, False, "drawn / taken"),
]


def team_page(t, D, NAMES, box, recs, preview_slugs, season_label, coach=None):
    T = D["teams"]; me = T[t]; teams = list(T)
    rows = []
    for lab, fa, fd, dec, ah, dh, note in STATS:
        va = {x: fa(T[x]) for x in teams}; vd = {x: fd(T[x]) for x in teams}
        ra, rd = ranks(va, ah), ranks(vd, dh)
        f = (lambda v: sgn(v, dec)) if lab.startswith("Goals vs") else (lambda v: num(v, dec))
        rows.append(f'<tr><td>{lab}{f"<small>{E(note)}</small>" if note else ""}</td>'
                    f'<td class="{tier(ra[t])}">{f(va[t])}<small>{ordinal(ra[t])}</small></td>'
                    f'<td class="{tier(rd[t])}">{f(vd[t])}<small>{ordinal(rd[t])}</small></td></tr>')
    r = recs.get(t, dict(w=0, l=0, otl=0, gp=0, gf=0, ga=0, pts=0))
    share = {x: T[x]["axgpct"] for x in teams}; rs = ranks(share)
    qa = ranks({x: T[x]["o"]["qual"] for x in teams}); qd = ranks({x: T[x]["d"]["qual"] for x in teams}, False)
    net = {x: T[x]["luck"]["net"] / max(T[x]["luck"]["gp"], 1) for x in teams}; rn = ranks(net)
    sos = ranks({x: T[x]["sos"]["all"] for x in teams})
    ppr = ranks({x: T[x]["o"]["st"] for x in teams}); pkr = ranks({x: T[x]["d"]["st"] for x in teams}, False)
    L = me["luck"]; n = max(L["gp"], 1)
    pg = L["net"] / n
    hot = "running hot: results ahead of its chances" if pg >= 0.25 else "running cold: results behind its chances" if pg <= -0.25 \
          else "slightly ahead of its chances" if pg >= 0.1 else "slightly behind its chances" if pg <= -0.1 else "results in line with its chances"
    name = NAMES[t]
    bullets = [
        f"The {E(name)} are {r['w']}-{r['l']}-{r['otl']} ({r['pts']} points in {r['gp']} games), scoring {num(r['gf'] / max(r['gp'], 1))} and allowing {num(r['ga'] / max(r['gp'], 1))} goals per game.",
        f"5v5 expected goals share: {num(me['axgpct'], 1)}% ({ordinal(rs[t])}). Attack ranks {ordinal(qa[t])} in 5v5 xG per 60; defense ranks {ordinal(qd[t])}.",
        f"Goals vs expected: {sgn(L['net'] / n)} per game ({ordinal(rn[t])}), {hot}.",
        f"Special teams: power play ranks {ordinal(ppr[t])} in xG created, penalty kill ranks {ordinal(pkr[t])} in xG allowed. Schedule so far ranks {ordinal(sos[t])} toughest.",
    ]
    if coach: bullets.append(f'Head coach: <a href="/coaches/{coach["slug"]}/">{E(coach["name"])}</a>, since {coach["since_txt"]} ({coach["rec"]} since 2017-18).')
    # schedule: finished games from box scores, then the next games from the matchup data
    sched = []
    for g in box:
        if t not in (g["away"], g["home"]): continue
        home = g["home"] == t; k, o = ("h", "a") if home else ("a", "h")
        opp = g["away"] if home else g["home"]
        gf, ga = (g["score"][1], g["score"][0]) if home else (g["score"][0], g["score"][1])
        res = ("W" if gf > ga else "L") + f" {gf}–{ga}" + (f" {g['lpt']}" if g["lpt"] in ("OT", "SO") else "")
        we = g["we"][k]; x5 = g[k]["xg5pct"]
        sched.append(f'<tr><td>{nice_date(g["date"])}</td><td class="l">{"vs." if home else "at"} <a href="/teams/{opp.lower()}/">{E(NAMES[opp])}</a></td>'
                     f'<td class="{"w" if gf > ga else ""}">{res}</td><td>{num(g[k]["xg"])}–{num(g[o]["xg"])}</td>'
                     f'<td class="{tier(33 - round(x5 / 100 * 32) if x5 is not None else 16)}">{num(x5, 1) + "%" if x5 is not None else "–"}</td>'
                     f'<td class="{tier(33 - round(we / 100 * 32))}">{we:.0f}%</td>'
                     f'<td><a href="/games/{slug(g["date"], g["away"], g["home"])}/">Box score</a></td></tr>')
    for nx in (me.get("log") or {}).get("next", []):
        home = nx["home"]; a, h = (nx["opp"], t) if home else (t, nx["opp"]); s = slug(nx["date"], a, h)
        link = f'<a href="/games/{s}/">Preview</a>' if s in preview_slugs else ""
        sched.append(f'<tr><td>{nice_date(nx["date"])}</td><td class="l">{"vs." if home else "at"} <a href="/teams/{nx["opp"].lower()}/">{E(NAMES[nx["opp"]])}</a></td>'
                     f'<td colspan="4" style="text-align:left;color:var(--mute)">Upcoming</td><td>{link}</td></tr>')
    body = (f'<p class="crumbs"><a href="/">Expected Gino</a> › <a href="/teams/">Teams</a></p>'
            f'<h1>{E(name)} {season_label} advanced stats</h1>'
            f'<ul class="lede">{"".join(f"<li>{b}</li>" for b in bullets)}</ul>'
            f'<h2>Attack and defense, with NHL rank</h2>'
            f'<div class="tbl"><table><thead><tr><th>Stat</th><th>Attack</th><th>Defense</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
            f'<p class="note">Rank 1st = best on that side (for defense, fewest allowed; for goals vs expected, most goals saved). Green is the top two-fifths of the league, red the bottom two-fifths.</p>'
            + trend_block(t, box, NAMES) +
            f'<h2>Schedule and results</h2>'
            f'<div class="tbl"><table><thead><tr><th>Date</th><th class="l">Opponent</th><th>Result</th><th>xG</th><th>5v5 xG share</th><th>Deserve to win</th><th></th></tr></thead><tbody>{"".join(sched)}</tbody></table></div>'
            f'<p class="note">xG is all situations with a goalie in net (for–against). Deserve to win: how often {E(name)} win if every unblocked shot in the game is replayed with its expected-goal chance; a tie splits evenly.</p>')
    desc = f"{name} {season_label} advanced stats: expected goals, shot quality, special teams and goaltending with NHL ranks, plus every game's box score."
    return f"{name} {season_label} advanced stats | Expected Gino", desc, body


def teams_index(D, NAMES, recs, season_label):
    T = D["teams"]; teams = list(T)
    cols = [("Record", None), ("Pts%", lambda x: recs.get(x, {}).get("ptspct", 0), 3, True),
            ("GF/G", lambda x: recs[x]["gf"] / recs[x]["gp"] if recs.get(x, {}).get("gp") else 0, 2, True),
            ("GA/G", lambda x: recs[x]["ga"] / recs[x]["gp"] if recs.get(x, {}).get("gp") else 0, 2, False),
            ("5v5 xG%", lambda x: T[x]["axgpct"], 1, True),
            ("xGF/60", lambda x: T[x]["o"]["qual"], 2, True), ("xGA/60", lambda x: T[x]["d"]["qual"], 2, False),
            ("PP xG/60", lambda x: T[x]["o"]["st"], 2, True), ("PK xGA/60", lambda x: T[x]["d"]["st"], 2, False),
            ("G vs xG/GP", lambda x: T[x]["luck"]["net"] / max(T[x]["luck"]["gp"], 1), 2, True)]
    R = {c[0]: ranks({x: c[1](x) for x in teams}, c[3]) for c in cols if c[1]}
    order = sorted(teams, key=lambda x: -T[x]["axgpct"])
    trs = []
    for x in order:
        r = recs.get(x, dict(w=0, l=0, otl=0))
        tds = [f'<td data-v="0"><a href="/teams/{x.lower()}/">{E(NAMES[x])}</a></td>',
               f'<td data-v="{recs.get(x, {}).get("pts", 0)}">{r["w"]}-{r["l"]}-{r["otl"]}</td>']
        for lab, f, dec, hg in cols[1:]:
            v = f(x); txt = (sgn(v, dec) if lab.startswith("G vs") else (f"{v:.3f}".lstrip("0") if lab == "Pts%" else num(v, dec)))
            cls = tier(R[lab][x]) if lab in ("5v5 xG%", "xGF/60", "xGA/60", "PP xG/60", "PK xGA/60") else ""
            tds.append(f'<td class="{cls}" data-v="{v if hg else -v}">{txt}</td>')
        trs.append(f"<tr>{''.join(tds)}</tr>")
    heads = '<th>Team</th><th class="sort">Record</th>' + "".join(
        f'<th class="sort"{" aria-sort=descending" if c[0] == "5v5 xG%" else ""}>{c[0]}</th>' for c in cols[1:])
    body = (f'<p class="crumbs"><a href="/">Expected Gino</a> › Teams</p><h1>NHL team advanced stats, {season_label}</h1>'
            + quad_block(D, NAMES, recs) +
            f'<h2>All teams</h2><p class="sub">Sorted by 5v5 expected goals share. Click a column to re-sort (best first); click a team for its full page and box scores.</p>'
            f'<div class="tbl"><table data-sort><thead><tr>{heads}</tr></thead><tbody>{"".join(trs)}</tbody></table></div>'
            f'<p class="note">5v5 rates are per 60 minutes, score and venue adjusted. G vs xG/GP: goals for minus xG plus xG against minus goals against, per game (positive = results running ahead of the chances). Green and red shade the top and bottom two-fifths.</p>')
    return f"NHL team advanced stats {season_label} | Expected Gino", \
        "Every NHL team's expected goals, shot quality, special teams and record vs xG, with league ranks. Updated daily.", body


def xg_chart(g, NAMES):
    W, H, L, R_, T_, B_ = 820, 280, 46, 84, 14, 34
    end = g["end"]; tl = g["tl"]
    cum = [[(0, 0.0)], [(0, 0.0)]]
    for t, s, x, _ in tl:
        cum[s].append((t, cum[s][-1][1] + x))
    for s in (0, 1): cum[s].append((end, cum[s][-1][1]))
    ymax = max(0.5, cum[0][-1][1], cum[1][-1][1]); top = (int(ymax * 2) + 1) / 2 if ymax < 4 else int(ymax) + 1
    X = lambda t: L + (W - L - R_) * t / end; Y = lambda v: T_ + (H - T_ - B_) * (1 - v / top)
    col = ["var(--a)", "var(--b)"]
    parts = []
    step = 0.5 if top <= 3 else 1
    v = 0.0
    while v <= top + 1e-9:
        parts.append(f'<line x1="{L}" x2="{W - R_}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="var(--grid)" stroke-width="1"/>'
                     f'<text x="{L - 8}" y="{Y(v) + 4:.1f}" text-anchor="end" font-size="12" fill="var(--mute)">{v:g}</text>')
        v += step
    for p, t0 in enumerate([0, 1200, 2400] + ([3600] if end > 3600 else [])):
        t1 = min(t0 + 1200, end) if t0 < 3600 else end
        if p: parts.append(f'<line x1="{X(t0):.1f}" x2="{X(t0):.1f}" y1="{T_}" y2="{H - B_}" stroke="var(--line)" stroke-width="1" stroke-dasharray="3 3"/>')
        parts.append(f'<text x="{(X(t0) + X(t1)) / 2:.1f}" y="{H - 12}" text-anchor="middle" font-size="12" fill="var(--mute)">{"OT" if t0 >= 3600 else ["1st", "2nd", "3rd"][p]}</text>')
    for s in (0, 1):
        pts = cum[s]; d = f"M{X(0):.1f},{Y(0):.1f}"
        for (t, v), (_, pv) in zip(pts[1:], pts[:-1]):
            d += f"H{X(t):.1f}V{Y(v):.1f}"
        parts.append(f'<path d="{d}" fill="none" stroke="{col[s]}" stroke-width="2.25" stroke-linejoin="round"/>')
    lab = sorted([(cum[s][-1][1], s) for s in (0, 1)])
    ly = [Y(lab[0][0]), Y(lab[1][0])]
    if ly[0] - ly[1] < 16: ly[1] = ly[0] - 16
    for (v, s), y in zip(lab, ly):
        team = g["away"] if s == 0 else g["home"]
        parts.append(f'<text x="{W - R_ + 8}" y="{y + 4:.1f}" font-size="13" font-weight="600" fill="var(--ink)">{team} {v:.2f}</text>')
    for q in g["goals"]:
        s = q["s"]; series = cum[s]; v = 0.0
        for t, c in series:
            if t <= q["t"]: v = c
        tip = f'{clock(q["t"])} {g["away"] if s == 0 else g["home"]} goal' + (f' ({q["st"]})' if q["st"] else "") + (f': {q["who"]}' if q["who"] else "")
        parts.append(f'<circle cx="{X(q["t"]):.1f}" cy="{Y(v):.1f}" r="5.5" fill="{col[s]}" stroke="var(--card)" stroke-width="2"><title>{E(tip)}</title></circle>')
    data = json.dumps([[[t, round(v, 3)] for t, v in cum[s]] for s in (0, 1)], separators=(",", ":"))
    svg = (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Cumulative expected goals through the game: {E(g["away"])} {cum[0][-1][1]:.2f}, {E(g["home"])} {cum[1][-1][1]:.2f}">'
           f'{"".join(parts)}<line class="hl" x1="0" x2="0" y1="{T_}" y2="{H - B_}" stroke="var(--mute)" stroke-width="1" visibility="hidden"/>'
           f'<rect x="{L}" y="{T_}" width="{W - L - R_}" height="{H - T_ - B_}" fill="transparent"/></svg>')
    js = ("<script>(()=>{const box=document.currentScript.previousElementSibling,svg=box.querySelector('svg'),hl=svg.querySelector('.hl'),tip=box.querySelector('.xtip'),"
          f"C={data},END={end},L={L},R={R_},W={W},NM={json.dumps([g['away'], g['home']])};"
          "const at=(s,t)=>{let v=0;for(const[p,c]of C[s]){if(p<=t)v=c;else break}return v};"
          "const clk=t=>t>=3600?`OT ${Math.floor((t-3600)/60)}:${String(Math.floor((t-3600)%60)).padStart(2,'0')}`:`P${Math.floor(t/1200)+1} ${Math.floor(t%1200/60)}:${String(Math.floor(t%60)).padStart(2,'0')}`;"
          "svg.addEventListener('pointermove',e=>{const r=svg.getBoundingClientRect(),sx=(e.clientX-r.left)*W/r.width;if(sx<L||sx>W-R){hl.setAttribute('visibility','hidden');tip.hidden=true;return}"
          "const t=(sx-L)/(W-L-R)*END;hl.setAttribute('x1',sx);hl.setAttribute('x2',sx);hl.setAttribute('visibility','visible');"
          "tip.innerHTML=`<b>${clk(t)}</b><br>${NM[0]} ${at(0,t).toFixed(2)} xG<br>${NM[1]} ${at(1,t).toFixed(2)} xG`;tip.hidden=false;"
          "const bx=box.getBoundingClientRect(),x=e.clientX-bx.left;tip.style.left=(x>bx.width*.6?x-tip.offsetWidth-12:x+12)+'px';tip.style.top='8px'});"
          "svg.addEventListener('pointerleave',()=>{hl.setAttribute('visibility','hidden');tip.hidden=true})})()</script>")
    legend = (f'<div class="legend"><span><i class="dot" style="background:var(--a)"></i>{E(NAMES[g["away"]])}</span>'
              f'<span><i class="dot" style="background:var(--b)"></i>{E(NAMES[g["home"]])}</span><span style="color:var(--mute)">● goal</span></div>')
    return legend + f'<div class="chart">{svg}<div class="xtip" hidden></div></div>' + js


def box_page(g, NAMES):
    a, h = g["away"], g["home"]; A, Hn = NAMES[a], NAMES[h]; sa, sh = g["score"]
    fin = "Final" + (f" ({g['lpt']})" if g["lpt"] in ("OT", "SO") else "")
    win = A if sa > sh else Hn; we = g["we"]
    wa, wh = we["a"], we["h"]
    fav = (A, wa) if wa >= wh else (Hn, wh)
    upset = (sa > sh) != (wa >= wh)
    line = (f"Based on the chances, the {E(fav[0])} win this game {fav[1]:.0f}% of the time."
            + (f" The {E(win)} won anyway." if upset and abs(wa - wh) >= 10 else ""))
    rows = [("Goals", sa, sh, "{}"), ("Expected goals (xG)", g["a"]["xg"], g["h"]["xg"], "{:.2f}"),
            ("5v5 xG", g["a"]["xg5"], g["h"]["xg5"], "{:.2f}"),
            ("5v5 xG share", g["a"]["xg5pct"], g["h"]["xg5pct"], "{:.1f}%"),
            ("Shots on goal", g["a"]["sog"], g["h"]["sog"], "{}"), ("Shot attempts", g["a"]["att"], g["h"]["att"], "{}"),
            ("High-danger chances", g["a"]["hd"], g["h"]["hd"], "{}"),
            ("Power-play goals", g["a"]["ppg"], g["h"]["ppg"], "{}"), ("Power-play xG", g["a"]["ppxg"], g["h"]["ppxg"], "{:.2f}")]
    def cell(v, o, f):
        if v is None: return "<td>–</td>"
        return f'<td class="{"w" if o is not None and v > o else ""}">{f.format(v)}</td>'
    trs = "".join(f"<tr><td>{lab}</td>{cell(x, y, f)}{cell(y, x, f)}</tr>" for lab, x, y, f in rows)
    gls = "".join(f'<tr><td>{clock(q["t"])}</td><td><i class="dot" style="background:var(--{"a" if q["s"] == 0 else "b"})"></i>{a if q["s"] == 0 else h}</td>'
                  f'<td style="text-align:left">{E(q["who"])}</td><td>{q["st"]}</td></tr>' for q in g["goals"])
    if g["lpt"] == "SO": gls += f'<tr><td>SO</td><td colspan="3" style="text-align:left">{E(win)} win the shootout</td></tr>'
    gk = "".join(f'<tr><td>{E(x["name"])}</td><td>{x["team"]}</td><td>{x["sv"]}/{x["sa"]}</td><td>{x["ga"]}</td><td>{num(x["xga"])}</td>'
                 f'<td class="{"r2" if x["gsax"] > 0.5 else "r4" if x["gsax"] < -0.5 else ""}">{sgn(x["gsax"])}</td></tr>' for x in g["goalies"])
    tp = "".join(f'<tr><td>{E(x["name"])}</td><td>{x["team"]}</td><td>{x["sh"]}</td><td>{num(x["xg"])}</td><td>{x["g"]}</td></tr>' for x in g["top"])
    body = (f'<p class="crumbs"><a href="/">Expected Gino</a> › <a href="/teams/{a.lower()}/">{E(A)}</a> · <a href="/teams/{h.lower()}/">{E(Hn)}</a></p>'
            f'<h1>{E(A)} {sa}, {E(Hn)} {sh}</h1><p class="sub">{fin} · {nice_date(g["date"])}, {g["date"][:4]}</p>'
            f'<div class="wexp"><p>{line}</p><div class="bar" role="img" aria-label="Deserve to win: {E(a)} {wa:.0f}%, {E(h)} {wh:.0f}%">'
            f'<span style="width:{wa}%;background:var(--a)"></span><span style="width:{wh}%;background:var(--b)"></span></div>'
            f'<p class="note" style="margin-left:0">Deserve to win: {a} {wa:.0f}% · {h} {wh:.0f}%. Every unblocked shot at a goalie is replayed with its expected-goal chance; a tie splits evenly.</p></div>'
            f'<h2>Expected goals through the game</h2>{xg_chart(g, NAMES)}'
            f'<h2>Box score</h2><div class="tbl"><table><thead><tr><th></th><th>{a}</th><th>{h}</th></tr></thead><tbody>{trs}</tbody></table></div>'
            f'<p class="note">xG counts unblocked shots at a goalie (empty net excluded), all situations unless marked 5v5. High-danger chances: shots with at least a 20% chance of scoring.</p>'
            f'<div class="two"><div><h2>Goals</h2><div class="tbl"><table><thead><tr><th>Time</th><th>Team</th><th style="text-align:left">Scorer</th><th></th></tr></thead><tbody>{gls}</tbody></table></div></div>'
            f'<div><h2>Goalies</h2><div class="tbl"><table><thead><tr><th>Goalie</th><th>Team</th><th>Saves</th><th>GA</th><th>xGA</th><th>Saved vs xG</th></tr></thead><tbody>{gk}</tbody></table></div></div></div>'
            f'<h2>Top skaters by expected goals</h2><div class="tbl"><table><thead><tr><th>Skater</th><th>Team</th><th>Unblocked shots</th><th>xG</th><th>Goals</th></tr></thead><tbody>{tp}</tbody></table></div>'
            f'<p class="note">Team pages: <a href="/teams/{a.lower()}/">{E(A)}</a> · <a href="/teams/{h.lower()}/">{E(Hn)}</a></p>')
    title = f"{A} {sa}, {Hn} {sh} ({g['date']}) box score and expected goals | Expected Gino"
    desc = f"{a} {sa}, {h} {sh} on {g['date']}: expected goals, shots, high-danger chances, goalies and who deserved to win."
    return title, desc, body


def build(SITE, tpl, data, NAMES, preview_slugs):
    head = tpl.split("<body__PRESET__>")[0].replace("__VER__", "")
    bp = os.path.join(SITE, "data", "box.json")
    box = json.load(open(bp))["games"] if os.path.exists(bp) else []
    s = str(data["season"]); season_label = f"{s[:4]}-{s[6:]}"
    recs = records(box); n = 0
    def write(path, title, desc, body, canon, extra=""):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w").write(shell(head, title, desc, "t" if canon.startswith(("/teams", "/coaches")) else "g", body, canon, extra))
    keep = ("d", "opp", "home", "res", "x5", "xf", "xa", "gf", "ga", "sa", "hdf", "hda", "pp", "url")
    json.dump(dict(lg=league_avgs(box), teams={t: [{k: r[k] for k in keep} for r in trend_data(t, box)] for t in data["teams"]}),
              open(os.path.join(SITE, "data", "trends.json"), "w"), separators=(",", ":"))
    write(os.path.join(SITE, "teams", "index.html"), *teams_index(data, NAMES, recs, season_label), "/teams/", SORT_JS + QUAD_CSS + QUAD_JS)
    d = coach_tables(os.path.join(os.path.dirname(SITE), "cache", "coach_games.csv"))
    S = coach_summary(d, data["season"]) if d is not None else {}
    by_team = {v["team"]: v for v in S.values() if v["team"]}
    for t in data["teams"]:
        write(os.path.join(SITE, "teams", t.lower(), "index.html"), *team_page(t, data, NAMES, box, recs, preview_slugs, season_label, by_team.get(t)), f"/teams/{t.lower()}/", TREND_CSS + TREND_JS)
    for g in box:
        sl = slug(g["date"], g["away"], g["home"])
        if sl in preview_slugs: continue
        write(os.path.join(SITE, "games", sl, "index.html"), *box_page(g, NAMES), f"/games/{sl}/"); n += 1
    if d is not None:
        box_slugs = {slug(g["date"], g["away"], g["home"]) for g in box}
        write(os.path.join(SITE, "coaches", "index.html"), *coaches_index(d, S, NAMES, data["season"]), "/coaches/", SORT_JS)
        for c in S:
            write(os.path.join(SITE, "coaches", S[c]["slug"], "index.html"), *coach_page(c, d, S, NAMES, box_slugs), f"/coaches/{S[c]['slug']}/", TREND_CSS + TREND_JS + SORT_JS)
        json.dump(coach_card_data(d, S, data["games"]), open(os.path.join(SITE, "data", "coaches.json"), "w"), separators=(",", ":"))
    return len(data["teams"]), n


TREND_STATS = [  # key, label, unit, decimals, higher is good for the team?, series (rolling lines)
    ("x5", "5v5 xG share", "%", 1, True), ("xf", "Expected goals for", "per game", 2, True), ("xa", "Expected goals against", "per game", 2, False),
    ("gfx", "Goals for vs expected", "per game", 2, True), ("gax", "Goals against vs expected", "per game", 2, False),
    ("sa", "Shot attempt share", "%", 1, True), ("hd", "High-danger chances", "for / against", 1, True), ("pp", "Power-play xG", "per game", 2, True)]


def trend_data(t, box):
    """One row per finished game for team t: the values the trend chart plots."""
    rows = []
    for g in box:
        if t not in (g["away"], g["home"]): continue
        k, o = ("h", "a") if g["home"] == t else ("a", "h")
        gf, ga = (g["score"][1], g["score"][0]) if k == "h" else (g["score"][0], g["score"][1])
        if g["lpt"] == "SO": gf, ga = (gf - 1, ga) if gf > ga else (gf, ga - 1)   # shootout winner isn't a goal here
        en = sum(1 for q in g["goals"] if q["st"] == "EN" and q["s"] == (1 if k == "h" else 0))
        ena = sum(1 for q in g["goals"] if q["st"] == "EN" and q["s"] == (0 if k == "h" else 1))
        a, b = g[k], g[o]
        rows.append(dict(d=g["date"], opp=g["away"] if k == "h" else g["home"], home=k == "h", res=("W" if g["score"][1 if k == "h" else 0] > g["score"][0 if k == "h" else 1] else "L") + ("" if g["lpt"] == "REG" else " " + g["lpt"]),
                         x5=a["xg5pct"], xf=a["xg"], xa=b["xg"], gf=gf - en, ga=ga - ena, sa=round(100 * a["att"] / max(a["att"] + b["att"], 1), 1),
                         hdf=a["hd"], hda=b["hd"], pp=a["ppxg"], url=f"/games/{slug(g['date'], g['away'], g['home'])}/"))
    return rows


def league_avgs(box):
    n = 2 * len(box) or 1
    s = lambda f: sum(f(g, k) for g in box for k in ("a", "h")) / n
    return dict(x5=50.0, sa=50.0, xf=round(s(lambda g, k: g[k]["xg"]), 2), xa=round(s(lambda g, k: g[k]["xg"]), 2),
                hd=round(s(lambda g, k: g[k]["hd"]), 2), pp=round(s(lambda g, k: g[k]["ppxg"]), 2))


TREND_CSS = """<style>
.trend .pick{display:inline-flex;align-items:center;gap:10px;margin:4px 0 10px;font:600 14px Barlow,sans-serif;color:var(--mute);text-transform:uppercase;letter-spacing:.04em}
.trend .tsel{min-height:40px;padding:0 36px 0 12px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink);font:600 16px Barlow,sans-serif;text-transform:none;letter-spacing:0;cursor:pointer}
.trend .tc{position:relative}.trend svg{display:block;width:100%;height:auto;overflow:visible}
.trend .ttip{position:absolute;pointer-events:none;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:7px 10px;font-size:13px;box-shadow:0 4px 14px #0003;white-space:nowrap;z-index:2}
.trend .ttip[hidden]{display:none}
.trend .lg{display:flex;flex-wrap:wrap;gap:16px;font-size:13.5px;color:var(--ink);margin:2px 0 6px}
.trend .lg i{display:inline-block;width:18px;height:3px;border-radius:2px;vertical-align:middle;margin-right:6px}
.trend .lg i.dt{width:9px;height:9px;border-radius:50%}
.trend .lg i.rf{height:0;border-top:2px dashed var(--mute)}
</style>"""

TREND_JS = r"""<script>(()=>{
const box=document.querySelector(".trend");if(!box)return;const D=JSON.parse(box.querySelector("script[type='application/json']").textContent);
const svg=box.querySelector("svg"),tip=box.querySelector(".ttip"),lg=box.querySelector(".lg"),cap=box.querySelector(".tcap");
let W=860,H=300;const L=48,R=16,T=14,B=34,NS="http://www.w3.org/2000/svg",N=D.n||10;
const css=getComputedStyle(document.documentElement),A="var(--a)",B2="var(--b)";
const S={x5:{lab:"5v5 xG share",unit:"%",dec:1,ser:[["x5","5v5 xG share",A]],ref:D.lg.x5,refl:"50%"},
 xf:{lab:"Expected goals for",unit:"",dec:2,ser:[["xf","xG for",A]],ref:D.lg.xf,refl:"League avg"},
 xa:{lab:"Expected goals against",unit:"",dec:2,ser:[["xa","xG against",B2]],ref:D.lg.xa,refl:"League avg"},
 gfx:{lab:"Goals for vs expected",unit:"",dec:2,ser:[["gf","Goals for",A],["xf","xG for","var(--mute)"]],ref:null},
 gax:{lab:"Goals against vs expected",unit:"",dec:2,ser:[["ga","Goals against",B2],["xa","xG against","var(--mute)"]],ref:null},
 sa:{lab:"Shot attempt share",unit:"%",dec:1,ser:[["sa","Shot attempt share",A]],ref:D.lg.sa,refl:"50%"},
 hd:{lab:"High-danger chances",unit:"",dec:1,ser:[["hdf","For",A],["hda","Against",B2]],ref:D.lg.hd,refl:"League avg"},
 pp:{lab:"Power-play xG",unit:"",dec:2,ser:[["pp","PP xG",A]],ref:D.lg.pp,refl:"League avg"}};
const G=D.games,el=(n,a)=>{const e=document.createElementNS(NS,n);for(const k in a)e.setAttribute(k,a[k]);return e};
const roll=k=>G.map((_,i)=>{if(i<2)return null;const s=G.slice(Math.max(0,i-N+1),i+1).map(g=>g[k]).filter(v=>v!=null);return s.length?s.reduce((a,b)=>a+b,0)/s.length:null});
let cur="x5";
function draw(){const s=S[cur];W=Math.max(320,Math.round(box.querySelector(".tc").clientWidth||860));H=W<560?260:300;svg.replaceChildren();svg.setAttribute("viewBox",`0 0 ${W} ${H}`);
 const rs=s.ser.map(([k])=>roll(k)),pts=s.ser[0][0];
 const vals=[...s.ser.flatMap(([k])=>G.map(g=>g[k])),...rs.flat(),s.ref].filter(v=>v!=null);
 let lo=Math.min(...vals),hi=Math.max(...vals);if(s.unit==="%"){lo=Math.min(lo,40);hi=Math.max(hi,60)}else lo=0;
 const st=[.25,.5,1,2,2.5,5,10,20,25].find(x=>(hi-lo)/x<=5)||50;lo=Math.floor(lo/st)*st;hi=Math.ceil(hi/st)*st;if(s.unit==="%"){lo=Math.max(0,lo);hi=Math.min(100,hi)}
 const X=i=>L+(W-L-R)*(G.length<2?.5:i/(G.length-1)),Y=v=>T+(H-T-B)*(1-(v-lo)/(hi-lo));
 for(let v=lo;v<=hi+1e-9;v+=st){svg.append(el("line",{x1:L,x2:W-R,y1:Y(v),y2:Y(v),stroke:"var(--grid)","stroke-width":1}));
  const t=el("text",{x:L-8,y:Y(v)+4,"text-anchor":"end","font-size":12,fill:"var(--mute)"});t.textContent=(st<1?v.toFixed(st<.5?2:1):String(Math.round(v)))+(s.unit==="%"?"%":"");svg.append(t)}
 const SEA=D.axis==="season",months=[];G.forEach((g,i)=>{const m=SEA?g.s:g.d.slice(0,7);if(!months.length||months[months.length-1][0]!==m)months.push([m,i])});
 if(SEA)months.slice(1).forEach(([,i])=>svg.append(el("line",{x1:(X(i)+X(i-1))/2,x2:(X(i)+X(i-1))/2,y1:T,y2:H-B,stroke:"var(--line)","stroke-width":1})));
 let lastX=-99,lastT=null;months.forEach(([m,i])=>{if(X(i)-lastX<44&&lastT){lastT.remove()}lastX=X(i);const t=el("text",{x:X(i),y:H-10,"font-size":12,fill:"var(--mute)","text-anchor":X(i)-L<20?"start":"middle"});lastT=t;t.textContent=SEA?m:new Date(m+"-15T12:00:00").toLocaleDateString("en-US",{month:"short"});svg.append(t)});
 if(s.ref!=null)svg.append(el("line",{x1:L,x2:W-R,y1:Y(s.ref),y2:Y(s.ref),stroke:"var(--mute)","stroke-width":1.5,"stroke-dasharray":"5 4"}));
 if(s.ser.length===1)G.forEach((g,i)=>{if(g[pts]!=null)svg.append(el("circle",{cx:X(i),cy:Y(g[pts]),r:4,fill:s.ser[0][2],"fill-opacity":.28}))});
 s.ser.forEach(([k,,c],j)=>{let d="";rs[j].forEach((v,i)=>{if(v!=null)d+=(d?"L":"M")+X(i).toFixed(1)+","+Y(v).toFixed(1)});svg.append(el("path",{d,fill:"none",stroke:c,"stroke-width":2.5,"stroke-linejoin":"round","stroke-linecap":"round"}))});
 const hl=el("line",{y1:T,y2:H-B,stroke:"var(--mute)","stroke-width":1,visibility:"hidden"});svg.append(hl);
 const dots=s.ser.map(([,,c])=>{const d=el("circle",{r:5,fill:c,stroke:"var(--card)","stroke-width":2,visibility:"hidden"});svg.append(d);return d});
 svg.append(el("rect",{x:L,y:T,width:W-L-R,height:H-T-B,fill:"transparent"}));
 const f=v=>v==null?"–":v.toFixed(s.dec)+(s.unit==="%"?"%":"");
 svg.onpointermove=e=>{const r=svg.getBoundingClientRect(),sx=(e.clientX-r.left)*W/r.width;if(sx<L-6||sx>W-R+6){hide();return}
  const i=Math.max(0,Math.min(G.length-1,Math.round((sx-L)/(W-L-R)*(G.length-1)))),g=G[i];hl.setAttribute("x1",X(i));hl.setAttribute("x2",X(i));hl.setAttribute("visibility","visible");
  dots.forEach((d,j)=>{const v=rs[j][i];if(v==null){d.setAttribute("visibility","hidden");return}d.setAttribute("cx",X(i));d.setAttribute("cy",Y(v));d.setAttribute("visibility","visible")});
  tip.replaceChildren();const b=document.createElement("b");b.textContent=`${new Date(g.d+"T12:00:00").toLocaleDateString("en-US",{month:"short",day:"numeric"})} ${g.home?"vs.":"at"} ${g.opp} · ${g.res}`;tip.append(b);
  s.ser.forEach(([k,n],j)=>{const p=document.createElement("div");p.textContent=`${n}: ${f(g[k])} (${N}-game avg ${f(rs[j][i])})`;tip.append(p)});
  tip.hidden=false;const bx=box.querySelector(".tc").getBoundingClientRect(),x=e.clientX-bx.left;tip.style.left=(x>bx.width*.55?x-tip.offsetWidth-14:x+14)+"px";tip.style.top="6px"};
 const hide=()=>{hl.setAttribute("visibility","hidden");dots.forEach(d=>d.setAttribute("visibility","hidden"));tip.hidden=true};svg.onpointerleave=hide;
 svg.onclick=e=>{const r=svg.getBoundingClientRect(),sx=(e.clientX-r.left)*W/r.width,i=Math.round((sx-L)/(W-L-R)*(G.length-1));if(G[i]&&G[i].url)location.href=G[i].url};
 lg.replaceChildren();s.ser.forEach(([,n,c])=>{const sp=document.createElement("span"),i=document.createElement("i");i.style.background=c;sp.append(i,`${n}, ${N}-game average`);lg.append(sp)});
 if(s.ser.length===1){const sp=document.createElement("span"),i=document.createElement("i");i.className="dt";i.style.background=s.ser[0][2];i.style.opacity=.35;sp.append(i,"Single game");lg.append(sp)}
 if(s.ref!=null){const sp=document.createElement("span"),i=document.createElement("i");i.className="rf";sp.append(i,s.refl+" "+(s.unit==="%"?"":`(${s.ref.toFixed(s.dec)})`));lg.append(sp)}
 svg.setAttribute("aria-label",`${s.lab}, game by game with a ${N}-game rolling average`);
}
const sel=box.querySelector(".tsel");sel.value=cur;sel.onchange=()=>{cur=sel.value;draw()};
draw();let rw=0;new ResizeObserver(()=>{const w=box.querySelector(".tc").clientWidth;if(Math.abs(w-rw)>8){rw=w;draw()}}).observe(box.querySelector(".tc"));})()</script>"""


def trend_block(t, box, NAMES):
    G = trend_data(t, box)
    if len(G) < 3: return ""
    opts = "".join(f'<option value="{k}">{lab}</option>' for k, lab, *_ in TREND_STATS)
    data = json.dumps(dict(games=G, lg=league_avgs(box)), separators=(",", ":")).replace("</", "<\\/")
    return (f'<h2>Trends, game by game</h2><div class="trend"><label class="pick">Stat <select class="tsel">{opts}</select></label>'
            f'<div class="lg"></div><div class="tc"><svg role="img"></svg><div class="ttip" hidden></div></div>'
            f'<script type="application/json">{data}</script></div>'
            f'<p class="note">Dots are single games; lines are {E(NAMES[t])}\'s 10-game rolling average. Point at the chart for each game, click to open its box score. xG is all situations, empty net excluded; goals exclude empty-net goals and shootouts.</p>')


QUAD_CSS = """<style>
.quad .pick{display:inline-flex;align-items:center;gap:10px;margin:4px 0 8px;font:600 14px Barlow,sans-serif;color:var(--mute);text-transform:uppercase;letter-spacing:.04em}
.quad .tsel{min-height:40px;padding:0 36px 0 12px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink);font:600 16px Barlow,sans-serif;text-transform:none;letter-spacing:0;cursor:pointer}
.quad .qc{position:relative;max-width:900px}.quad svg{display:block;width:100%;height:auto;overflow:visible}
.quad .ttip{position:absolute;pointer-events:none;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:7px 10px;font-size:13px;box-shadow:0 4px 14px #0003;white-space:nowrap;z-index:2}
.quad .ttip[hidden]{display:none}.quad g.tm{cursor:pointer}.quad g.tm:hover circle,.quad g.tm:focus circle{stroke:var(--ink);stroke-width:2}
</style>"""

QUAD_JS = r"""<script>(()=>{
const box=document.querySelector(".quad");if(!box)return;const D=JSON.parse(box.querySelector("script[type='application/json']").textContent);
const svg=box.querySelector("svg"),tip=box.querySelector(".ttip"),sel=box.querySelector(".tsel"),NS="http://www.w3.org/2000/svg";
const el=(n,a)=>{const e=document.createElementNS(NS,n);for(const k in a)e.setAttribute(k,a[k]);return e};
const ord=n=>n+(n%100>=11&&n%100<=13?"th":{1:"st",2:"nd",3:"rd"}[n%10]||"th");
let RW=0;
function draw(){
  const m=sel.value,W=Math.max(320,Math.round(box.querySelector(".qc").clientWidth||900)),H=Math.round(Math.min(W*.72,640)),L=52,R=16,T=16,B=44,rad=W<560?11:15;RW=W;
  const pts=D.teams.map(t=>({...t,x:m==="5"?t.f5:t.fa,y:m==="5"?t.a5:t.aa}));
  const xs=pts.map(p=>p.x),ys=pts.map(p=>p.y),mx=xs.reduce((a,b)=>a+b,0)/xs.length,my=ys.reduce((a,b)=>a+b,0)/ys.length;
  const span=Math.max(Math.max(...xs)-Math.min(...xs),Math.max(...ys)-Math.min(...ys))/2*1.2;
  const x0=mx-span,x1=mx+span,y0=my-span,y1=my+span;   // same scale on both axes, centered on the league average
  const X=v=>L+(W-L-R)*(v-x0)/(x1-x0),Y=v=>T+(H-T-B)*(v-y0)/(y1-y0);   // fewer allowed = higher
  svg.replaceChildren();tip.hidden=true;svg.setAttribute("viewBox",`0 0 ${W} ${H}`);
  const step=[.05,.1,.2,.25,.5,1].find(s=>(x1-x0)/s<=7),dec=Math.round(step*100)%10?2:1;
  for(let v=Math.ceil(x0/step)*step;v<=x1;v+=step){svg.append(el("line",{x1:X(v),x2:X(v),y1:T,y2:H-B,stroke:"var(--grid)"}));const t=el("text",{x:X(v),y:H-B+18,"text-anchor":"middle","font-size":12,fill:"var(--mute)"});t.textContent=v.toFixed(dec);svg.append(t)}
  for(let v=Math.ceil(y0/step)*step;v<=y1;v+=step){svg.append(el("line",{x1:L,x2:W-R,y1:Y(v),y2:Y(v),stroke:"var(--grid)"}));const t=el("text",{x:L-8,y:Y(v)+4,"text-anchor":"end","font-size":12,fill:"var(--mute)"});t.textContent=v.toFixed(dec);svg.append(t)}
  // even xG share: xG for = xG against
  const lo=Math.max(x0,y0),hi=Math.min(x1,y1);svg.append(el("line",{x1:X(lo),y1:Y(lo),x2:X(hi),y2:Y(hi),stroke:"var(--mute)","stroke-width":1,"stroke-dasharray":"2 5",opacity:.7}));
  svg.append(el("line",{x1:X(mx),x2:X(mx),y1:T,y2:H-B,stroke:"var(--mute)","stroke-width":1.5,"stroke-dasharray":"5 4"}));
  svg.append(el("line",{x1:L,x2:W-R,y1:Y(my),y2:Y(my),stroke:"var(--mute)","stroke-width":1.5,"stroke-dasharray":"5 4"}));
  const q=(x,y,a,b,txt)=>{const t=el("text",{x,y,"text-anchor":a,"font-size":W<560?11:13,"font-weight":600,fill:"var(--mute)","dominant-baseline":b});t.textContent=txt;svg.append(t)};
  q(W-R-6,T+6,"end","hanging","Strong both ways");q(L+6,T+6,"start","hanging","Defense first");q(W-R-6,H-B-8,"end","auto","Offense first");q(L+6,H-B-8,"start","auto","Struggling both ways");
  const ax=(x,y,txt,rot)=>{const t=el("text",{x,y,"text-anchor":"middle","font-size":12.5,fill:"var(--ink)","font-weight":600});if(rot)t.setAttribute("transform",`rotate(-90 ${x} ${y})`);t.textContent=txt;svg.append(t)};
  ax((L+W-R)/2,H-6,(m==="5"?"5v5 xG created per 60":"xG created per game")+" →");ax(14,(T+H-B)/2,(m==="5"?"5v5 xG allowed per 60":"xG allowed per game")+" (fewer = higher) →",true);
  // place labels, nudging overlaps apart
  const P=pts.map(p=>({p,cx:X(p.x),cy:Y(p.y),x:X(p.x),y:Y(p.y)}));
  for(let it=0;it<120;it++){let moved=false;for(let i=0;i<P.length;i++)for(let j=i+1;j<P.length;j++){const a=P[i],b=P[j],dx=b.x-a.x,dy=b.y-a.y,d=Math.hypot(dx,dy)||.01,need=rad*2+1;
    if(d<need){const s=(need-d)/2,ux=dx/d,uy=dy/d;a.x-=ux*s;a.y-=uy*s;b.x+=ux*s;b.y+=uy*s;moved=true}}
    P.forEach(a=>{a.x+=(a.cx-a.x)*.05;a.y+=(a.cy-a.y)*.05;a.x=Math.min(W-R-rad,Math.max(L+rad,a.x));a.y=Math.min(H-B-rad,Math.max(T+rad,a.y))});if(!moved)break}
  P.forEach(a=>{if(Math.hypot(a.x-a.cx,a.y-a.cy)>3)svg.append(el("line",{x1:a.cx,y1:a.cy,x2:a.x,y2:a.y,stroke:"var(--mute)","stroke-width":1}))});
  P.forEach(a=>{const g=el("g",{class:"tm",tabindex:0,role:"link","aria-label":`${a.p.name}: ${a.p.x.toFixed(2)} created, ${a.p.y.toFixed(2)} allowed`});
    const good=(a.p.x-mx)-(a.p.y-my),c=good>0?"var(--a)":"var(--b)";
    g.append(el("circle",{cx:a.x,cy:a.y,r:rad,fill:"var(--card)",stroke:c,"stroke-width":2.5}));
    const t=el("text",{x:a.x,y:a.y+.5,"text-anchor":"middle","dominant-baseline":"middle","font-size":W<560?8.5:10.5,"font-weight":700,fill:"var(--ink)"});t.textContent=a.p.t;g.append(t);
    const show=e=>{tip.replaceChildren();const b=document.createElement("b");b.textContent=a.p.name;tip.append(b);
      const r1=document.createElement("div");r1.textContent=`Created: ${a.p.x.toFixed(2)} (${ord(m==="5"?a.p.rf5:a.p.rfa)})`;const r2=document.createElement("div");r2.textContent=`Allowed: ${a.p.y.toFixed(2)} (${ord(m==="5"?a.p.ra5:a.p.raa)})`;
      const r3=document.createElement("div");r3.textContent=`5v5 xG share: ${a.p.sh.toFixed(1)}% · Record ${a.p.rec}`;tip.append(r1,r2,r3);tip.hidden=false;
      const bx=box.querySelector(".qc").getBoundingClientRect(),sx=a.x*bx.width/W,sy=a.y*bx.height/H;tip.style.left=(sx>bx.width*.6?sx-tip.offsetWidth-rad-8:sx+rad+8)+"px";tip.style.top=Math.max(0,sy-30)+"px"};
    g.onpointerenter=show;g.onfocus=show;g.onpointerleave=()=>tip.hidden=true;g.onblur=()=>tip.hidden=true;
    g.onclick=()=>location.href=a.p.url;g.onkeydown=e=>{if(e.key==="Enter")location.href=a.p.url};svg.append(g)});
  svg.setAttribute("aria-label",`League map: every team's ${m==="5"?"5v5 xG created and allowed per 60":"xG created and allowed per game"}`);
}
sel.onchange=draw;draw();new ResizeObserver(()=>{const w=box.querySelector(".qc").clientWidth;if(Math.abs(w-RW)>8)draw()}).observe(box.querySelector(".qc"));
})()</script>"""


def quad_block(D, NAMES, recs):
    T = D["teams"]; teams = list(T)
    f5 = {t: T[t]["o"]["qual"] for t in teams}; a5 = {t: T[t]["d"]["qual"] for t in teams}
    fa = {t: T[t]["all"]["xf"] for t in teams}; aa = {t: T[t]["all"]["xa"] for t in teams}
    rf5, ra5, rfa, raa = ranks(f5), ranks(a5, False), ranks(fa), ranks(aa, False)
    rows = [dict(t=t, name=NAMES[t], f5=round(f5[t], 3), a5=round(a5[t], 3), fa=fa[t], aa=aa[t], rf5=rf5[t], ra5=ra5[t], rfa=rfa[t], raa=raa[t],
                 sh=T[t]["axgpct"], rec=(lambda r: f"{r['w']}-{r['l']}-{r['otl']}")(recs.get(t, dict(w=0, l=0, otl=0))), url=f"/teams/{t.lower()}/") for t in teams]
    data = json.dumps(dict(teams=rows), separators=(",", ":")).replace("</", "<\\/")
    return (f'<h2>League map: attack vs. defense</h2><div class="quad"><label class="pick">Show <select class="tsel"><option value="5">5v5, adjusted, per 60</option><option value="a">All situations, per game</option></select></label>'
            f'<div class="qc"><svg role="img"></svg><div class="ttip" hidden></div></div><script type="application/json">{data}</script></div>'
            f'<p class="note">Right = creates more expected goals; up = allows fewer. Dashed lines are the league average, the dotted diagonal is an even xG share (teams above it out-chance opponents). Blue ring = better than average overall, orange = worse. Point at a team for its numbers and ranks; click for its page.</p>')



# ---------------------------------------------------------------- coaches
import re as _re

def cslug(name):
    import unicodedata
    n = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return _re.sub(r"[^a-z0-9]+", "-", n.lower().replace("'", "").replace(".", "")).strip("-")


def since_txt(v, first):
    return "before 2017-18" if v == first else f"{nice_date(v, False)}, {v[:4]}"


def season_lab(s):
    s = str(int(s)); return f"{s[2:4]}-{s[6:]}"


def coach_tables(path):
    import pandas as pd
    if not os.path.exists(path): return None
    d = pd.read_csv(path).sort_values(["date", "game"])
    d["pts"] = d.res.map({"W": 2, "OTL": 1, "L": 0})
    return d


def rec_str(x):
    w, l, o = int((x.res == "W").sum()), int((x.res == "L").sum()), int((x.res == "OTL").sum())
    return f"{w}-{l}-{o}"


def coach_summary(d, season):
    """Per coach: name, current team (if coaching this season), stint start, record and 5v5 xG share since 2017-18."""
    out = {}
    last = d[d.season == season].groupby("team").tail(1).set_index("team").coach.to_dict()   # who's behind each bench now
    cur = {c: t for t, c in last.items()}
    for c, x in d.groupby("coach"):
        team = cur.get(c)
        since = None
        if team:   # start of the current, unbroken stint with this team
            tg = d[d.team == team].sort_values(["date", "game"]).reset_index(drop=True)
            k = len(tg) - 1
            while k > 0 and tg.coach[k - 1] == c: k -= 1
            since = tg.date[k]
        out[c] = dict(name=c, slug=cslug(c), team=team, since=since, since_txt=since_txt(since, d[d.team == team].date.min()) if since else None, gp=len(x), rec=rec_str(x), ptspct=x.pts.sum() / (2 * len(x)),
                      share=100 * x.xf5.sum() / (x.xf5.sum() + x.xa5.sum()), vs_exp=x.vs_exp.mean(),
                      seasons=sorted(x.season.unique().tolist()), teams=list(dict.fromkeys(x.team.tolist())))
    return out


def h2h(d, a, b):
    x = d[(d.coach == a) & (d.opp_coach == b)]
    if x.empty: return None
    return dict(n=len(x), rec=rec_str(x), vs=x.vs_exp.mean(), share=100 * x.xf5.sum() / (x.xf5.sum() + x.xa5.sum()), exp=x.exp5.mean(),
                games=[dict(date=r.date, team=r.team, opp=r.opp, home=int(r.home), score=f"{r.gf}-{r.ga}" + ("" if r.lpt == "REG" else f" {r.lpt}"), res=r.res,
                            share=r.share5, exp=r.exp5, vs=r.vs_exp) for r in x.sort_values("date", ascending=False).itertuples()])


def coach_page(c, d, S, NAMES, box_slugs):
    import pandas as pd
    x = d[d.coach == c]; me = S[c]
    # season table with league ranks among that season's coach-team stints of 20+ games
    rows = []
    for (s_, t), y in x.groupby(["season", "team"], sort=False):
        sea = d[d.season == s_].groupby(["team", "coach"]).agg(xf=("xf5", "sum"), xa=("xa5", "sum"), n=("game", "size"))
        sea = sea[sea.n >= 20]; sea["sh"] = 100 * sea.xf / (sea.xf + sea.xa); sea["fpg"] = sea.xf / sea.n; sea["apg"] = sea.xa / sea.n
        k = (t, c); rk = lambda col, asc=False: (int(sea[col].rank(ascending=asc, method="min")[k]), len(sea)) if k in sea.index else None
        sh = 100 * y.xf5.sum() / (y.xf5.sum() + y.xa5.sum())
        rows.append(dict(season=s_, team=t, gp=len(y), rec=rec_str(y), pct=y.pts.sum() / (2 * len(y)), sh=sh, f=y.xf5.mean(), a=y.xa5.mean(),
                         rsh=rk("sh"), rf=rk("fpg"), ra=rk("apg", True)))
    def rk_cell(v, r, fmt):
        if r is None: return f"<td>{fmt(v)}</td>"
        return f'<td class="{tier(round((r[0] - 1) / max(r[1] - 1, 1) * 31) + 1)}">{fmt(v)}<small>{ordinal(r[0])}</small></td>'
    trs = "".join(f'<tr><td>{season_lab(r["season"])}</td><td class="l"><a href="/teams/{r["team"].lower()}/">{E(NAMES.get(r["team"], r["team"]))}</a></td><td>{r["gp"]}</td><td>{r["rec"]}</td>'
                  f'<td>{r["pct"]:.3f}'.replace("0.", ".", 1) + "</td>" + rk_cell(r["sh"], r["rsh"], lambda v: f"{v:.1f}%") + rk_cell(r["f"], r["rf"], lambda v: f"{v:.2f}") + rk_cell(r["a"], r["ra"], lambda v: f"{v:.2f}") + "</tr>"
                  for r in rows)
    # head to head
    hh = []
    for oc, y in x.groupby("opp_coach"):
        if not isinstance(oc, str): continue
        hh.append((len(y), oc, rec_str(y), y.vs_exp.mean(), y.pts.sum() / (2 * len(y))))
    hh.sort(key=lambda r: (-r[0], r[1]))
    hrows = "".join(f'<tr><td data-v="0" class="l"><a href="/coaches/{cslug(oc)}/">{E(oc)}</a></td><td data-v="{n}">{n}</td><td data-v="{p:.4f}">{rec}</td>'
                    f'<td data-v="{v:.3f}" class="{"r2" if v >= 3 else "r4" if v <= -3 else ""}">{sgn(v, 1)}</td></tr>' for n, oc, rec, v, p in hh)
    # trend data
    G = [dict(d=r.date, s=season_lab(r.season), opp=f"{r.opp} ({r.team})", home=bool(r.home), res=r.res if r.lpt == "REG" else f"{r.res} {r.lpt}",
              x5=r.share5, xf=round(r.xf, 3), xa=round(r.xa, 3), gf=int(r.gf), ga=int(r.ga),
              url=(f"/games/{slug(r.date, r.opp if r.home else r.team, r.team if r.home else r.opp)}/" if slug(r.date, r.opp if r.home else r.team, r.team if r.home else r.opp) in box_slugs else ""))
         for r in x.itertuples()]
    lg = dict(x5=50.0, xf=round(d.xf.mean(), 2), xa=round(d.xa.mean(), 2))
    data = json.dumps(dict(games=G, lg=lg, n=20, axis="season"), separators=(",", ":")).replace("</", "<\\/")
    opts = "".join(f'<option value="{k}">{lab}</option>' for k, lab in (("x5", "5v5 xG share"), ("xf", "Expected goals for"), ("xa", "Expected goals against"), ("gfx", "Goals for vs expected"), ("gax", "Goals against vs expected")))
    trend = (f'<h2>Trends, game by game</h2><div class="trend"><label class="pick">Stat <select class="tsel">{opts}</select></label>'
             f'<div class="lg"></div><div class="tc"><svg role="img"></svg><div class="ttip" hidden></div></div><script type="application/json">{data}</script></div>'
             f'<p class="note">Dots are single games; lines are 20-game rolling averages across his teams. Vertical lines mark new seasons.</p>')
    now = f'Head coach of the <a href="/teams/{me["team"].lower()}/">{E(NAMES[me["team"]])}</a> since {me["since_txt"]}.' if me["team"] else "Not a head coach this season."
    teams = ", ".join(E(NAMES.get(t, t)) for t in me["teams"])
    bullets = [now, f'Since 2017-18: {me["rec"]} in {me["gp"]} games ({me["ptspct"]:.3f}'.replace("(0.", "(.") + f' points percentage) with {teams}.',
               f'His teams have taken {me["share"]:.1f}% of 5v5 expected goals.']
    body = (f'<p class="crumbs"><a href="/">Expected Gino</a> › <a href="/coaches/">Coaches</a></p><h1>{E(c)}</h1>'
            f'<ul class="lede">{"".join(f"<li>{b}</li>" for b in bullets)}</ul>'
            f'<h2>By season</h2><div class="tbl"><table><thead><tr><th>Season</th><th class="l">Team</th><th>GP</th><th>Record</th><th>Pts%</th><th>5v5 xG share</th><th>5v5 xG for / gm</th><th>5v5 xG against / gm</th></tr></thead><tbody>{trs}</tbody></table></div>'
            f'<p class="note">Ranks are among every coach with 20+ games behind one bench that season (1st = best; for xG against, fewest). Regular season only, from 2017-18.</p>'
            + trend +
            f'<h2>Head to head</h2><div class="tbl"><table data-sort><thead><tr><th>Opposing coach</th><th class="sort" aria-sort="descending">Games</th><th class="sort">Record</th><th class="sort">5v5 xG vs expected</th></tr></thead><tbody>{hrows}</tbody></table></div>'
            f'<p class="note">5v5 xG vs expected: how much of the 5v5 expected goals his team took in those games beyond what the two teams\' season-long 5v5 rates and home ice predicted, in percentage points per game. It cancels out a strong team simply beating a weak one. Click a column to sort.</p>')
    title = f"{c} coaching record and expected goals since 2017-18 | Expected Gino"
    desc = f"{c}: record, 5v5 expected goals by season with ranks, game-by-game trends and head-to-head against every coach since 2017-18."
    return title, desc, body


def coaches_index(d, S, NAMES, season):
    act = sorted([v for v in S.values() if v["team"]], key=lambda v: v["team"])
    cur = d[d.season == season]
    def row(v):
        y = cur[(cur.coach == v["name"]) & (cur.team == v["team"])]
        sh = 100 * y.xf5.sum() / (y.xf5.sum() + y.xa5.sum()) if len(y) else 50
        return (f'<tr><td data-v="0" class="l"><a href="/coaches/{v["slug"]}/">{E(v["name"])}</a></td><td data-v="0" class="l"><a href="/teams/{v["team"].lower()}/">{E(NAMES[v["team"]])}</a></td>'
                f'<td data-v="{-int(v["since"].replace("-", ""))}">{v["since_txt"]}</td><td data-v="{v["gp"]}">{v["gp"]}</td><td data-v="{v["ptspct"]:.4f}">{v["rec"]}</td>'
                f'<td data-v="{v["share"]:.2f}">{v["share"]:.1f}%</td><td data-v="{sh:.2f}">{sh:.1f}%</td></tr>')
    past = sorted([v for v in S.values() if not v["team"]], key=lambda v: v["name"].split()[-1])
    body = (f'<p class="crumbs"><a href="/">Expected Gino</a> › Coaches</p><h1>NHL head coaches</h1>'
            f'<p class="sub">Every head coach since 2017-18: records, 5v5 expected goals and head-to-head. Click a column to sort.</p>'
            f'<h2>Behind a bench this season</h2><div class="tbl"><table data-sort><thead><tr><th>Coach</th><th>Team</th><th class="sort">Since</th><th class="sort">GP since 2017-18</th><th class="sort">Record</th><th class="sort">Career 5v5 xG share</th><th class="sort" aria-sort="descending">This season</th></tr></thead><tbody>{"".join(row(v) for v in act)}</tbody></table></div>'
            f'<h2>Other head coaches since 2017-18</h2><p>' + " · ".join(f'<a href="/coaches/{v["slug"]}/">{E(v["name"])}</a> ({v["rec"]})' for v in past) + '</p>'
            f'<p class="note">Records and xG are regular season only, from 2017-18. "Since" is the start of his current stint with that team.</p>')
    return "NHL head coaches: records and expected goals | Expected Gino", "Every NHL head coach since 2017-18: records, 5v5 expected goals by season and head-to-head results.", body


def coach_card_data(d, S, games):
    """For each matchup on the slate: both current head coaches and their head-to-head since 2017-18."""
    cur_coach = {v["team"]: v["name"] for v in S.values() if v["team"]}
    out = {}
    for g in games:
        a, h = g["a"], g["h"]; ca, ch = cur_coach.get(a), cur_coach.get(h)
        if not ca or not ch: continue
        def one(c): v = S[c]; return dict(name=c, slug=v["slug"], since=v["since_txt"], rec=v["rec"], gp=v["gp"], share=round(v["share"], 1))
        hh = h2h(d, ca, ch)
        out[f"{a}-{h}"] = dict(a=one(ca), h=one(ch), h2h=None if not hh else dict(n=hh["n"], rec=hh["rec"], vs=round(hh["vs"], 1), share=round(hh["share"], 1), exp=round(hh["exp"], 1),
                                                                                       games=[{k: (round(v, 1) if isinstance(v, float) else v) for k, v in q.items()} for q in hh["games"][:8]]))
    return out
