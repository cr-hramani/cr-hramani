#!/usr/bin/env python3
"""Threat Hunt: turn a GitHub contribution calendar into an animated SVG mini-game.

A magnifier "search head" hunts through the contribution grid. Every day with
contributions is an event: the hunter visits them nearest-first, each captured
cell flashes and becomes an outlined "indexed" box, busy days pop a +notable
tag, and the HUD odometers count events and notables. When the grid is
cleared a summary is shown, then the hunt loops.

Standard library only. Usage:
  GITHUB_TOKEN=... python3 hunt.py --user <login> --out dist
  python3 hunt.py --input calendar.json --out dist      (offline / testing)
"""
import argparse
import datetime as dt
import json
import math
import os
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

QUERY = """query($u:String!){ user(login:$u){ contributionsCollection { contributionCalendar {
  totalContributions weeks { contributionDays { date weekday contributionCount contributionLevel } } } } } }"""

LEVEL = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2, "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}

MONO = "ui-monospace, SFMono-Regular, 'Cascadia Code', Consolas, 'Liberation Mono', Menlo, monospace"
THEMES = {
    "dark": dict(bg="#0d1117", panel="#161b22", border="#30363d", text="#e6edf3", muted="#8b949e",
                 field="#79c0ff", string="#7ee787", cmd="#ff4d4d", accent="#ff0000", flash="#ffffff",
                 levels=["#161b22", "#4a0f0f", "#8a1414", "#c81a1a", "#ff0000"], hollow="#0d1117"),
}

W = 880
CELL, GAP = 11, 3
STEP = CELL + GAP
GRID_Y = 104
LH = 16  # odometer line height


def fetch(user: str, token: str) -> dict:
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"u": user}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "threat-hunt-svg"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.load(r)
    if "errors" in body:
        raise SystemExit(f"GraphQL error: {body['errors']}")
    return body["data"]["user"]["contributionsCollection"]["contributionCalendar"]


def plan(cal: dict) -> dict:
    """Lay out cells, pick the hunting route and the timeline."""
    weeks = cal["weeks"]
    x0 = (W - len(weeks) * STEP + GAP) / 2
    cells = []
    for wi, wk in enumerate(weeks):
        for d in wk["contributionDays"]:
            lvl = LEVEL.get(d["contributionLevel"], 0)
            cells.append(dict(date=d["date"], count=d["contributionCount"], lvl=lvl, wi=wi, wd=d["weekday"],
                              x=x0 + wi * STEP, y=GRID_Y + d["weekday"] * STEP))
    targets = [c for c in cells if c["count"] > 0]

    # nearest-first route from the left edge, middle row
    pos = (-2.0, 3.0)
    route, left = [], targets[:]
    while left:
        nxt = min(left, key=lambda c: (math.hypot(c["wi"] - pos[0], c["wd"] - pos[1]), c["wi"], c["wd"]))
        route.append((nxt, math.hypot(nxt["wi"] - pos[0], nxt["wd"] - pos[1])))
        pos = (nxt["wi"], nxt["wd"])
        left.remove(nxt)

    raw = [dist * 0.085 + 0.05 for _, dist in route]
    total_raw = sum(raw) or 1.0
    hunt = min(24.0, max(6.0, total_raw))
    scale = hunt / total_raw
    start = 1.0
    t, times = start, []
    for r in raw:
        t += r * scale
        times.append(t)
    end_hunt = (times[-1] if times else start) + 0.6
    period = end_hunt + 5.0
    return dict(cells=cells, route=[c for c, _ in route], times=times, start=start, end_hunt=end_hunt,
                period=period, x0=x0, weeks=weeks, total=cal["totalContributions"])


def render(p: dict, theme: str, user: str) -> str:
    c = THEMES[theme]
    T = p["period"]

    def pct(sec: float) -> str:
        return f"{max(0.0, min(100.0, sec / T * 100)):.3f}%"

    route, times = p["route"], p["times"]
    notables = [cell for cell in route if cell["lvl"] >= 3]
    total = sum(cell["count"] for cell in route)
    busiest = max(route, key=lambda cell: cell["count"]) if route else None
    grid_h = 7 * STEP - GAP
    H = GRID_Y + grid_h + 56

    css, body = [], []
    css.append(f"""
text {{ font-family: {MONO}; }}
.t {{ fill: {c['text']}; }} .m {{ fill: {c['muted']}; }} .f {{ fill: {c['field']}; }}
.s {{ fill: {c['string']}; }} .c {{ fill: {c['cmd']}; font-weight: 700; }}
.cell {{ stroke: transparent; stroke-width: 1.4; transform-box: fill-box; transform-origin: center; }}
.pop {{ opacity: 0; font-size: 10.5px; font-weight: 700; fill: {c['accent']}; paint-order: stroke; stroke: {c['bg']}; stroke-width: 3.5px; stroke-linejoin: round; }}
#overlay {{ opacity: 0; }}
#ring {{ animation: ring .9s ease-out infinite; transform-box: fill-box; transform-origin: center; }}
@keyframes ring {{ from {{ transform: scale(.6); opacity: .9; }} to {{ transform: scale(1.8); opacity: 0; }} }}
@media (prefers-reduced-motion: reduce) {{ * {{ animation: none !important; }} #hunter {{ display: none; }} }}
""")

    # window chrome (matches the hero banner)
    body.append(f'<rect x="1" y="1" width="{W-2}" height="{H-2}" rx="12" fill="{c["bg"]}" stroke="{c["border"]}"/>')
    body.append(f'<path d="M1 13 a12 12 0 0 1 12 -12 H{W-13} a12 12 0 0 1 12 12 V38 H1 Z" fill="{c["panel"]}"/>')
    body.append(f'<line x1="1" y1="38" x2="{W-1}" y2="38" stroke="{c["border"]}"/>')
    for i, col in enumerate(("#ff5f56", "#ffbd2e", "#27c93f")):
        body.append(f'<circle cx="{22 + i*20}" cy="19.5" r="6" fill="{col}"/>')
    body.append(f'<text x="{W/2}" y="24" text-anchor="middle" font-size="12.5" class="m">Threat Hunt \u2014 index=contributions</text>')

    # HUD: query on the left, odometers on the right
    q = [("| ", "c"), ("hunt ", "c"), ("index", "f"), ("=", "m"), ("contributions ", "t"),
         ("user", "f"), ("=", "m"), (f'"{user}" ', "s"), ("| ", "c"), ("where ", "c"), ("count", "f"), ("&gt;0", "t")]
    body.append('<text x="26" y="66" font-size="13.5">' + "".join(
        f'<tspan class="{k}">{tok.replace(" ", "&#160;")}</tspan>' for tok, k in q) + "</text>")

    def odometer(name: str, x_right: float, digits: int, steps: list, final: int) -> None:
        """steps: [(sec, value)] ascending. Draw `digits` wheels ending at x_right."""
        cw = 9.6
        x_left = x_right - digits * cw
        body.append(f'<clipPath id="clip-{name}"><rect x="{x_left-1}" y="{66-13}" width="{digits*cw+2}" height="{LH}"/></clipPath>')
        body.append(f'<g clip-path="url(#clip-{name})">')
        for k in range(digits):
            place = 10 ** (digits - 1 - k)
            frames, last = [f"0% {{ transform: translateY(0px); }}"], 0
            for sec, val in steps:
                dgt = (val // place) % 10
                if dgt != last:
                    frames.append(f"{pct(sec)} {{ transform: translateY({-dgt*LH}px); }}")
                    last = dgt
            frames.append(f"{pct(T - 0.6)} {{ transform: translateY(0px); }}")
            frames.append("100% { transform: translateY(0px); }")
            fin = (final // place) % 10
            css.append(f"@keyframes {name}{k} {{ {' '.join(frames)} }}")
            css.append(f"#{name}{k} {{ transform: translateY({-fin*LH}px); animation: {name}{k} {T:.2f}s steps(1, end) infinite; }}")
            col = "".join(f'<text x="{x_left + k*cw}" y="{66 + j*LH}" font-size="15" font-weight="700" fill="{c["accent"]}">{j}</text>'
                          for j in range(10))
            body.append(f'<g id="{name}{k}">{col}</g>')
        body.append("</g>")

    ev_digits = max(4, len(str(total)))
    nt_digits = max(2, len(str(len(notables))))
    xr = W - 26
    score, ev_steps = 0, []
    for cell, sec in zip(route, times):
        score += cell["count"]
        ev_steps.append((sec, score))
    nt, nt_steps = 0, []
    for cell, sec in zip(route, times):
        if cell["lvl"] >= 3:
            nt += 1
            nt_steps.append((sec, nt))
    odometer("nt", xr, nt_digits, nt_steps, len(notables))
    nt_label_x = xr - nt_digits * 9.6 - 8
    body.append(f'<text x="{nt_label_x}" y="66" text-anchor="end" font-size="11" class="m">NOTABLES</text>')
    ev_right = nt_label_x - 72
    odometer("ev", ev_right, ev_digits, ev_steps, total)
    body.append(f'<text x="{ev_right - ev_digits*9.6 - 8}" y="66" text-anchor="end" font-size="11" class="m">EVENTS</text>')

    # month labels
    prev = None
    for wi, wk in enumerate(p["weeks"]):
        first = wk["contributionDays"][0]["date"]
        mon = dt.date.fromisoformat(first).strftime("%b")
        if mon != prev and wi < len(p["weeks"]) - 2:
            if prev is not None or wk["contributionDays"][0]["weekday"] == 0:
                body.append(f'<text x="{p["x0"] + wi*STEP}" y="{GRID_Y - 8}" font-size="10" class="m">{mon}</text>')
            prev = mon
        elif prev is None:
            prev = mon

    # grid
    cap_index = {id(cell): i for i, cell in enumerate(route)}
    pops = []
    for n, cell in enumerate(p["cells"]):
        fill = c["levels"][cell["lvl"]]
        attrs = f'x="{cell["x"]:.1f}" y="{cell["y"]}" width="{CELL}" height="{CELL}" rx="2.5" fill="{fill}"'
        i = cap_index.get(id(cell))
        if i is None:
            body.append(f'<rect class="cell" {attrs}/>')
            continue
        sec = times[i]
        css.append(
            f"@keyframes c{n} {{ 0%, {pct(sec)} {{ fill: {fill}; stroke: transparent; transform: scale(1); }} "
            f"{pct(sec + 0.12)} {{ fill: {c['flash']}; stroke: {c['flash']}; transform: scale(1.5); }} "
            f"{pct(sec + 0.45)} {{ fill: {c['hollow']}; stroke: {fill if cell['lvl'] > 1 else c['levels'][2]}; transform: scale(1); }} "
            f"{pct(T - 0.7)} {{ fill: {c['hollow']}; stroke: {fill if cell['lvl'] > 1 else c['levels'][2]}; transform: scale(1); }} "
            f"100% {{ fill: {fill}; stroke: transparent; transform: scale(1); }} }}")
        css.append(f".c{n} {{ animation: c{n} {T:.2f}s linear infinite; }}")
        body.append(f'<rect class="cell c{n}" {attrs}><title>{cell["date"]}: {cell["count"]} contributions</title></rect>')
        if cell["lvl"] >= 3:
            css.append(
                f"@keyframes p{n} {{ 0%, {pct(sec)} {{ opacity: 0; transform: translateY(0); }} "
                f"{pct(sec + 0.1)} {{ opacity: 1; transform: translateY(0); }} "
                f"{pct(sec + 0.8)} {{ opacity: 1; transform: translateY(-12px); }} "
                f"{pct(sec + 1.3)} {{ opacity: 0; transform: translateY(-18px); }} 100% {{ opacity: 0; }} }}")
            css.append(f".p{n} {{ animation: p{n} {T:.2f}s ease-out infinite; }}")
            tx = min(max(cell["x"] + CELL / 2, 40), W - 40)
            pops.append(f'<text class="pop p{n}" x="{tx:.1f}" y="{cell["y"] - 8}" text-anchor="middle">+notable</text>')

    # the hunter: magnifier that glides cell to cell
    start_x, start_y = p["x0"] - 26, GRID_Y + 3 * STEP + CELL / 2
    exit_x = p["x0"] + len(p["weeks"]) * STEP + 14
    hk = [f"0% {{ transform: translate({start_x:.1f}px,{start_y:.1f}px); opacity: 0; }}",
          f"{pct(0.5)} {{ opacity: 1; }}",
          f"{pct(p['start'])} {{ transform: translate({start_x:.1f}px,{start_y:.1f}px); }}"]
    for cell, sec in zip(route, times):
        hk.append(f"{pct(sec)} {{ transform: translate({cell['x'] + CELL/2:.1f}px,{cell['y'] + CELL/2:.1f}px); }}")
    last_y = (route[-1]["y"] + CELL / 2) if route else start_y
    hk.append(f"{pct(p['end_hunt'])} {{ transform: translate({exit_x:.1f}px,{last_y:.1f}px); opacity: 1; }}")
    hk.append(f"{pct(p['end_hunt'] + 0.3)} {{ transform: translate({exit_x:.1f}px,{last_y:.1f}px); opacity: 0; }}")
    hk.append(f"100% {{ transform: translate({start_x:.1f}px,{start_y:.1f}px); opacity: 0; }}")
    css.append(f"@keyframes hunt {{ {' '.join(hk)} }}")
    css.append(f"#hunter {{ animation: hunt {T:.2f}s linear infinite; }}")
    body.append(
        f'<g id="hunter"><circle id="ring" cx="0" cy="0" r="9" fill="none" stroke="{c["accent"]}" stroke-width="1.5"/>'
        f'<circle cx="0" cy="0" r="7.5" fill="{c["accent"]}" fill-opacity=".18" stroke="{c["accent"]}" stroke-width="2.4"/>'
        f'<line x1="5.6" y1="5.6" x2="12" y2="12" stroke="{c["accent"]}" stroke-width="3.2" stroke-linecap="round"/></g>')

    body.extend(pops)  # notable tags draw above the hunter

    # summary overlay at the end of each round
    css.append(f"@keyframes ov {{ 0%, {pct(p['end_hunt'] + 0.2)} {{ opacity: 0; }} {pct(p['end_hunt'] + 0.8)} {{ opacity: 1; }} "
               f"{pct(T - 0.9)} {{ opacity: 1; }} {pct(T - 0.4)} {{ opacity: 0; }} 100% {{ opacity: 0; }} }}")
    css.append(f"#overlay {{ animation: ov {T:.2f}s ease-in-out infinite; }}")
    oy = GRID_Y + grid_h / 2
    if busiest:
        bday = dt.date.fromisoformat(busiest["date"]).strftime("%d %b %Y")
        line2 = f"{total:,} events indexed \u00b7 {len(notables)} notables \u00b7 busiest day {bday} ({busiest['count']})"
    else:
        line2 = "no events found \u2014 time to push something"
    body.append(
        f'<g id="overlay"><rect x="{W/2 - 300}" y="{oy - 30}" width="600" height="60" rx="8" fill="{c["panel"]}" '
        f'fill-opacity=".96" stroke="{c["accent"]}" stroke-width="1.5"/>'
        f'<text x="{W/2}" y="{oy - 6}" text-anchor="middle" font-size="15" font-weight="700" fill="{c["accent"]}">\u2713 HUNT COMPLETE</text>'
        f'<text x="{W/2}" y="{oy + 16}" text-anchor="middle" font-size="12.5" class="t">{escape(line2)}</text></g>')

    # footer: legend + refresh stamp
    fy = GRID_Y + grid_h + 30
    lx = p["x0"]
    body.append(f'<text x="{lx}" y="{fy}" font-size="10.5" class="m">less</text>')
    for i, col in enumerate(c["levels"]):
        body.append(f'<rect x="{lx + 30 + i*14}" y="{fy - 9}" width="{CELL}" height="{CELL}" rx="2.5" fill="{col}"/>')
    body.append(f'<text x="{lx + 30 + 5*14 + 4}" y="{fy}" font-size="10.5" class="m">more</text>')
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%d %b %Y %H:%M UTC")
    body.append(f'<text x="{W - lx}" y="{fy}" text-anchor="end" font-size="10.5" class="m">'
                f'{p["total"]:,} contributions in the last year \u00b7 refreshed {stamp}</text>')

    head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" '
            f'aria-label="Threat Hunt: a magnifier hunts through {escape(user)}\'s contribution graph, '
            f'{total} contributions, {len(notables)} notable days.">')
    return head + "<style>" + "\n".join(css) + "</style>" + "\n".join(body) + "</svg>"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", default=os.environ.get("GITHUB_REPOSITORY_OWNER", ""))
    ap.add_argument("--input", help="calendar JSON (GraphQL response or the contributionCalendar object)")
    ap.add_argument("--out", default="dist")
    a = ap.parse_args()
    if a.input:
        data = json.loads(Path(a.input).read_text(encoding="utf-8"))
        cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"] if "data" in data else data
    else:
        token = os.environ.get("GITHUB_TOKEN")
        if not (token and a.user):
            raise SystemExit("need --user and GITHUB_TOKEN (or --input)")
        cal = fetch(a.user, token)
    p = plan(cal)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    f = out / "hunt.svg"
    f.write_text(render(p, "dark", a.user or "you"), encoding="utf-8")
    print(f, f.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
