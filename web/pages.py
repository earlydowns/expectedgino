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


def team_page(t, D, NAMES, box, recs, preview_slugs, season_label):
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
            f'<p class="sub">Sorted by 5v5 expected goals share. Click a column to re-sort (best first); click a team for its full page and box scores.</p>'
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
        open(path, "w").write(shell(head, title, desc, "t" if canon.startswith("/teams") else "g", body, canon, extra))
    write(os.path.join(SITE, "teams", "index.html"), *teams_index(data, NAMES, recs, season_label), "/teams/", SORT_JS)
    for t in data["teams"]:
        write(os.path.join(SITE, "teams", t.lower(), "index.html"), *team_page(t, data, NAMES, box, recs, preview_slugs, season_label), f"/teams/{t.lower()}/")
    for g in box:
        sl = slug(g["date"], g["away"], g["home"])
        if sl in preview_slugs: continue
        write(os.path.join(SITE, "games", sl, "index.html"), *box_page(g, NAMES), f"/games/{sl}/"); n += 1
    return len(data["teams"]), n
