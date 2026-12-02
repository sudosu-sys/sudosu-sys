#!/usr/bin/env python3
"""Generate styled GitHub stat cards (SVG) for a profile README.

Runs in GitHub Actions with a personal token in GH_TOKEN (scopes: repo, read:user,
read:org) so private repos and private contributions are counted.
Uses only the Python standard library.

    GH_TOKEN=... python3 scripts/gen_stats.py sudosu-sys assets
    python3 scripts/gen_stats.py --mock sudosu-sys assets   # fake data, for previewing
"""
import datetime as dt
import html
import json
import os
import random
import sys
import urllib.request

# ---------------------------------------------------------------- settings
IGNORED_LANGUAGES = set()      # e.g. {"HTML", "Jupyter Notebook"}
MAX_LANGUAGES = 8              # anything beyond goes into "Other"

FONT = "'Segoe UI', Ubuntu, 'Helvetica Neue', Helvetica, Arial, sans-serif"
MONO = "'SF Mono', 'Fira Code', Consolas, 'Liberation Mono', monospace"
BG_TOP, BG_BOTTOM = "#0d1117", "#111827"
BORDER, TILE_BG, TILE_BORDER = "#30363d", "#161b22", "#21262d"
TEXT, MUTED = "#e6edf3", "#8b949e"
ACCENTS = ["#00c6ff", "#0072ff", "#00e676", "#ffb300", "#ff3d00", "#a3e635", "#22d3ee", "#f59e0b"]
STRIP = ["#020617", "#0b3d91", "#00c6ff"]                       # top edge of each card
HEAT = ["#161b22", "#0b4f6c", "#0072ff", "#00c6ff", "#00e676"]   # empty -> busiest
FALLBACK_LANG_COLORS = ["#3572A5", "#f1e05a", "#3178c6", "#e34c26", "#563d7c", "#00ADD8", "#b07219", "#89e051"]
OTHER_COLOR = "#6e7681"
WIDTH = 840
PAD = 28


# ---------------------------------------------------------------- GitHub API
def gql(token, query, variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "profile-stats-generator"},
    )
    with urllib.request.urlopen(req, timeout=90) as r:
        data = json.load(r)
    if data.get("errors"):
        sys.exit(f"GitHub API error: {data['errors']}")
    return data["data"]


USER_Q = """query($login:String!){ user(login:$login){
  login createdAt followers{totalCount}
  pullRequests{totalCount} issues{totalCount}
  contributionsCollection{ contributionCalendar{ totalContributions
    weeks{ contributionDays{ date contributionCount weekday } } } } } }"""

REPOS_Q = """query($login:String!,$after:String){ user(login:$login){
  repositories(first:100, after:$after, ownerAffiliations:OWNER, isFork:false){
    totalCount pageInfo{hasNextPage endCursor}
    nodes{ stargazerCount
      languages(first:20, orderBy:{field:SIZE, direction:DESC}){ edges{ size node{ name color } } } } } } }"""

YEAR_Q = """query($login:String!,$from:DateTime!,$to:DateTime!){ user(login:$login){
  contributionsCollection(from:$from, to:$to){ totalCommitContributions restrictedContributionsCount
    contributionCalendar{ totalContributions weeks{ contributionDays{ date contributionCount } } } } } }"""


def fetch(login, token):
    user = gql(token, USER_Q, {"login": login})["user"]
    if not user:
        sys.exit(f"User {login} not found")

    repos, after, repo_total = [], None, 0
    while True:
        page = gql(token, REPOS_Q, {"login": login, "after": after})["user"]["repositories"]
        repo_total = page["totalCount"]
        repos += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]

    days, commits, contributions = {}, 0, 0
    now = dt.datetime.now(dt.timezone.utc)
    for year in range(int(user["createdAt"][:4]), now.year + 1):
        start = f"{year}-01-01T00:00:00Z"
        end = now.strftime("%Y-%m-%dT%H:%M:%SZ") if year == now.year else f"{year}-12-31T23:59:59Z"
        cc = gql(token, YEAR_Q, {"login": login, "from": start, "to": end})["user"]["contributionsCollection"]
        commits += cc["totalCommitContributions"] + cc["restrictedContributionsCount"]
        contributions += cc["contributionCalendar"]["totalContributions"]
        for w in cc["contributionCalendar"]["weeks"]:
            for d in w["contributionDays"]:
                days[d["date"]] = d["contributionCount"]

    langs = {}
    for r in repos:
        for e in r["languages"]["edges"]:
            name = e["node"]["name"]
            if name in IGNORED_LANGUAGES:
                continue
            cur = langs.setdefault(name, {"size": 0, "color": e["node"]["color"]})
            cur["size"] += e["size"]

    return {
        "login": user["login"],
        "followers": user["followers"]["totalCount"],
        "prs": user["pullRequests"]["totalCount"],
        "issues": user["issues"]["totalCount"],
        "stars": sum(r["stargazerCount"] for r in repos),
        "repos": repo_total,
        "commits": commits,
        "contributions": contributions,
        "days": days,
        "calendar": user["contributionsCollection"]["contributionCalendar"],
        "languages": langs,
        "lang_repo_count": sum(1 for r in repos if r["languages"]["edges"]),
    }


def mock(login):
    random.seed(7)
    today = dt.date.today()
    days = {}
    for i in range(900):
        d = today - dt.timedelta(days=i)
        days[d.isoformat()] = 0 if random.random() < 0.3 else int(random.expovariate(1 / 5))
    for i in range(9):
        days[(today - dt.timedelta(days=i)).isoformat()] = random.randint(1, 9)
    start = today - dt.timedelta(days=364 + (today.weekday() + 1) % 7)
    weeks, d = [], start
    while d <= today:
        week = []
        for _ in range(7):
            if d <= today:
                week.append({"date": d.isoformat(), "contributionCount": days.get(d.isoformat(), 0),
                             "weekday": (d.weekday() + 1) % 7})
            d += dt.timedelta(days=1)
        weeks.append({"contributionDays": week})
    return {
        "login": login, "followers": 48, "prs": 137, "issues": 64, "stars": 212, "repos": 41,
        "commits": 3184, "contributions": 4021, "days": days,
        "calendar": {"totalContributions": sum(c["contributionCount"] for w in weeks for c in w["contributionDays"]),
                     "weeks": weeks},
        "languages": {
            "Python": {"size": 920000, "color": "#3572A5"}, "TypeScript": {"size": 610000, "color": "#3178c6"},
            "JavaScript": {"size": 420000, "color": "#f1e05a"}, "Go": {"size": 230000, "color": "#00ADD8"},
            "Shell": {"size": 120000, "color": "#89e051"}, "C++": {"size": 90000, "color": "#f34b7d"},
            "CSS": {"size": 70000, "color": "#563d7c"}, "Dockerfile": {"size": 30000, "color": "#384d54"},
            "Java": {"size": 25000, "color": "#b07219"}, "Lua": {"size": 9000, "color": "#000080"},
        },
        "lang_repo_count": 37,
    }


# ---------------------------------------------------------------- helpers
def esc(s):
    return html.escape(str(s), quote=True)


def fmt(n):
    if n >= 100_000:
        return f"{n / 1000:.0f}k"
    if n >= 10_000:
        return f"{n / 1000:.1f}k"
    return f"{n:,}"


def streaks(days):
    today = dt.date.today()
    counts = {dt.date.fromisoformat(k): v for k, v in days.items() if dt.date.fromisoformat(k) <= today}
    cur, d = 0, today
    if counts.get(d, 0) == 0:
        d -= dt.timedelta(days=1)
    while counts.get(d, 0) > 0:
        cur += 1
        d -= dt.timedelta(days=1)
    best = run = 0
    prev = None
    for day in sorted(counts):
        if counts[day] > 0:
            run = run + 1 if prev and (day - prev).days == 1 and counts.get(prev, 0) > 0 else 1
            best = max(best, run)
        prev = day
    busiest = max(counts.values(), default=0)
    return cur, best, busiest


def card(height, title, subtitle, body, right=""):
    stops = "".join(f'<stop offset="{i / (len(STRIP) - 1):.2f}" stop-color="{c}"/>'
                    for i, c in enumerate(STRIP))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" viewBox="0 0 {WIDTH} {height}">
<defs>
  <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{BG_TOP}"/><stop offset="1" stop-color="{BG_BOTTOM}"/></linearGradient>
  <linearGradient id="accent" x1="0" y1="0" x2="1" y2="0">{stops}</linearGradient>
  <clipPath id="round"><rect width="{WIDTH}" height="{height}" rx="14"/></clipPath>
</defs>
<style>
  text {{ font-family: {FONT}; }}
  .title {{ font-size: 20px; font-weight: 700; fill: {TEXT}; }}
  .sub {{ font-size: 12.5px; fill: {MUTED}; }}
  .mono {{ font-family: {MONO}; font-size: 11.5px; fill: {MUTED}; }}
  .in {{ animation: rise .6s ease-out both; }}
  @keyframes rise {{ from {{ opacity: 0; transform: translateY(6px); }} to {{ opacity: 1; transform: none; }} }}
</style>
<g clip-path="url(#round)">
  <rect width="{WIDTH}" height="{height}" fill="url(#bg)"/>
  <rect width="{WIDTH}" height="4" fill="url(#accent)"/>
</g>
<rect x=".5" y=".5" width="{WIDTH - 1}" height="{height - 1}" rx="14" fill="none" stroke="{BORDER}"/>
<text x="{PAD}" y="44" class="title">{esc(title)}</text>
<text x="{PAD}" y="64" class="sub">{esc(subtitle)}</text>
<text x="{WIDTH - PAD}" y="44" class="mono" text-anchor="end">{esc(right)}</text>
{body}
</svg>
'''


# ---------------------------------------------------------------- cards
def stats_card(s):
    cur, best, _ = streaks(s["days"])
    tiles = [
        ("Contributions", fmt(s["contributions"])), ("Commits", fmt(s["commits"])),
        ("Pull Requests", fmt(s["prs"])), ("Issues", fmt(s["issues"])),
        ("Stars Earned", fmt(s["stars"])), ("Repositories", fmt(s["repos"])),
        ("Current Streak", f"{cur} day{'s' if cur != 1 else ''}"),
        ("Longest Streak", f"{best} day{'s' if best != 1 else ''}"),
    ]
    cols, gap, th = 4, 14, 74
    tw = (WIDTH - 2 * PAD - (cols - 1) * gap) / cols
    body = []
    for i, (label, value) in enumerate(tiles):
        x = PAD + (i % cols) * (tw + gap)
        y = 88 + (i // cols) * (th + gap)
        c = ACCENTS[i % len(ACCENTS)]
        body.append(f'''<g class="in" style="animation-delay:{i * 70}ms">
  <rect x="{x:.1f}" y="{y}" width="{tw:.1f}" height="{th}" rx="10" fill="{TILE_BG}" stroke="{TILE_BORDER}"/>
  <rect x="{x:.1f}" y="{y + 14}" width="3" height="{th - 28}" rx="1.5" fill="{c}"/>
  <text x="{x + 18:.1f}" y="{y + 40}" font-size="26" font-weight="700" fill="{c}">{esc(value)}</text>
  <text x="{x + 18:.1f}" y="{y + 60}" font-size="11" font-weight="600" letter-spacing="1.2" fill="{MUTED}">{esc(label.upper())}</text>
</g>''')
    h = 88 + 2 * th + gap + PAD
    return card(h, "GitHub Stats", "All-time, public and private work",
                "\n".join(body), f"@{s['login']}")


def languages_card(s):
    langs = sorted(s["languages"].items(), key=lambda kv: kv[1]["size"], reverse=True)
    total = sum(v["size"] for _, v in langs) or 1
    if len(langs) > MAX_LANGUAGES:
        top = langs[:MAX_LANGUAGES - 1]
        rest = sum(v["size"] for _, v in langs[MAX_LANGUAGES - 1:])
        langs = top + [("Other", {"size": rest, "color": OTHER_COLOR})]
    items = [(n, v["size"] / total * 100, v["color"] or FALLBACK_LANG_COLORS[i % len(FALLBACK_LANG_COLORS)])
             for i, (n, v) in enumerate(langs)]

    bar_w, bar_y, bar_h = WIDTH - 2 * PAD, 88, 14
    segs, x = [], PAD
    for i, (_, pct, color) in enumerate(items):
        w = bar_w * pct / 100 if i < len(items) - 1 else PAD + bar_w - x
        segs.append(f'<rect x="{x:.2f}" y="{bar_y}" width="{max(w, 0):.2f}" height="{bar_h}" fill="{color}"/>')
        if i:
            segs.append(f'<rect x="{x - 1:.2f}" y="{bar_y}" width="2" height="{bar_h}" fill="{BG_TOP}"/>')
        x += w
    bar = f'''<defs><clipPath id="bar"><rect x="{PAD}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="7">
  <animate attributeName="width" from="0" to="{bar_w}" dur="1.1s" calcMode="spline" keySplines=".25 .1 .25 1" fill="freeze"/>
</rect></clipPath></defs>
<rect x="{PAD}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="7" fill="{TILE_BG}"/>
<g clip-path="url(#bar)">{''.join(segs)}</g>'''

    cols, row_h = 4, 30
    col_w = bar_w / cols
    legend = []
    for i, (name, pct, color) in enumerate(items):
        cx = PAD + (i % cols) * col_w
        cy = bar_y + bar_h + 34 + (i // cols) * row_h
        legend.append(f'''<g class="in" style="animation-delay:{300 + i * 60}ms">
  <circle cx="{cx + 6:.1f}" cy="{cy - 4}" r="5.5" fill="{color}"/>
  <text x="{cx + 20:.1f}" y="{cy}" font-size="13.5" font-weight="600" fill="{TEXT}">{esc(name)}</text>
  <text x="{cx + col_w - 18:.1f}" y="{cy}" class="mono" text-anchor="end">{pct:.1f}%</text>
</g>''')
    rows = (len(items) + cols - 1) // cols
    h = bar_y + bar_h + 34 + (rows - 1) * row_h + PAD
    return card(h, "Most Used Languages",
                f"By code size across {s['lang_repo_count']} repositories",
                bar + "\n" + "\n".join(legend), "live, refreshed every 12h")


def calendar_card(s):
    cal = s["calendar"]
    weeks = cal["weeks"]
    counts = sorted(d["contributionCount"] for w in weeks for d in w["contributionDays"] if d["contributionCount"])
    q = [counts[int(len(counts) * f)] for f in (.25, .5, .75)] if counts else [1, 2, 3]

    def level(n):
        if n == 0:
            return 0
        return 1 if n <= q[0] else 2 if n <= q[1] else 3 if n <= q[2] else 4

    cell, gap = 11, 3
    step = cell + gap
    grid_w = len(weeks) * step - gap
    left = WIDTH - PAD - grid_w
    top = 104
    rects, months, last_month = [], [], None
    for wi, w in enumerate(weeks):
        x = left + wi * step
        for d in w["contributionDays"]:
            date = dt.date.fromisoformat(d["date"])
            wd = (date.weekday() + 1) % 7          # Sunday = 0, like GitHub
            n = d["contributionCount"]
            rects.append(f'<rect x="{x}" y="{top + wd * step}" width="{cell}" height="{cell}" rx="2.5" '
                         f'fill="{HEAT[level(n)]}"><title>{n} contribution{"s" if n != 1 else ""} on {date:%b %d, %Y}</title></rect>')
            if date.day <= 7 and wd == 0 and date.month != last_month and wi < len(weeks) - 2:
                months.append(f'<text x="{x}" y="{top - 9}" class="mono">{date:%b}</text>')
                last_month = date.month
    days_lbl = "".join(f'<text x="{left - 8}" y="{top + r * step + 9}" class="mono" text-anchor="end">{t}</text>'
                       for r, t in ((1, "Mon"), (3, "Wed"), (5, "Fri")))

    cur, best, busiest = streaks(s["days"])
    fy = top + 7 * step + 22
    lx = WIDTH - PAD - (36 + 5 * step + 30)
    legend = [f'<text x="{lx}" y="{fy}" class="mono">Less</text>']
    for i, c in enumerate(HEAT):
        legend.append(f'<rect x="{lx + 34 + i * step}" y="{fy - 10}" width="{cell}" height="{cell}" rx="2.5" fill="{c}" stroke="{TILE_BORDER if i == 0 else c}"/>')
    legend.append(f'<text x="{lx + 34 + 5 * step + 4}" y="{fy}" class="mono">More</text>')

    chips = []
    cx = PAD
    for label, value, color in (("Current streak", f"{cur}d", ACCENTS[2]),
                                ("Longest streak", f"{best}d", ACCENTS[3]),
                                ("Best day", f"{busiest}", ACCENTS[0])):
        chips.append(f'<text x="{cx}" y="{fy}" font-size="12.5" fill="{MUTED}">{label} '
                     f'<tspan font-weight="700" fill="{color}">{value}</tspan></text>')
        cx += 150

    h = fy + PAD - 4
    body = (f'<g class="in">{"".join(months)}{days_lbl}{"".join(rects)}</g>'
            + "".join(legend) + "".join(chips))
    return card(h, "Contributions",
                f"{cal['totalContributions']:,} in the last year, including private work",
                body, f"{dt.date.today():%b %d, %Y}")


# ---------------------------------------------------------------- main
def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    login = args[0] if args else os.environ.get("GITHUB_REPOSITORY_OWNER", "")
    out = args[1] if len(args) > 1 else "assets"
    if "--mock" in sys.argv:
        s = mock(login or "octocat")
    else:
        token = os.environ.get("GH_TOKEN")
        if not token:
            sys.exit("GH_TOKEN is empty: add a METRICS_TOKEN repository secret (Settings > Secrets and variables > Actions)")
        s = fetch(login, token)
    os.makedirs(out, exist_ok=True)
    for name, svg in (("stats.svg", stats_card(s)), ("languages.svg", languages_card(s)),
                      ("contributions.svg", calendar_card(s))):
        with open(os.path.join(out, name), "w", encoding="utf-8") as f:
            f.write(svg)
        print("wrote", os.path.join(out, name))


if __name__ == "__main__":
    main()
