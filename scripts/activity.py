"""Draw the last 28 complete days of daily activity in public, owned repos."""
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from html import escape
import json
import math
from pathlib import Path
import subprocess

DAYS = 28
OWNER = "skylar-deepmind"
LABELS = {"FullTake-review": "FullTake"}
COLORS = {"LexiCue": 0, "FullTake": 1, "Sonique": 2, "Other": 3}
QUERY = """
query($owner: String!, $start: DateTime!, $end: DateTime!) {
  user(login: $owner) {
    contributionsCollection(from: $start, to: $end) {
      commitContributionsByRepository(maxRepositories: 100) {
        repository { name owner { login } isPrivate isFork }
        contributions(first: 100) {
          pageInfo { hasNextPage }
          nodes { occurredAt commitCount }
        }
      }
    }
  }
}
"""


def fetch(start, end):
    payload = {"query": QUERY, "variables": {
        "owner": OWNER, "start": f"{start}T00:00:00Z", "end": f"{end}T23:59:59Z"
    }}
    result = subprocess.run(["gh", "api", "graphql", "--input", "-"],
                            input=json.dumps(payload), text=True, capture_output=True, check=True)
    data = json.loads(result.stdout)
    if data.get("errors"):
        raise RuntimeError("GitHub returned incomplete contribution data")
    rows = data["data"]["user"]["contributionsCollection"]["commitContributionsByRepository"]
    if len(rows) == 100:
        raise ValueError("Repository limit reached")
    return rows


def aggregate(rows, start):
    projects = defaultdict(lambda: [0] * DAYS)
    for row in rows:
        repo = row["repository"]
        if (repo["isPrivate"] or repo["isFork"] or repo["owner"]["login"] != OWNER
                or repo["name"] == OWNER):
            continue
        if row["contributions"]["pageInfo"]["hasNextPage"]:
            raise ValueError("Incomplete daily data")
        name = LABELS.get(repo["name"], repo["name"])
        for node in row["contributions"]["nodes"]:
            index = (date.fromisoformat(node["occurredAt"][:10]) - start).days
            if 0 <= index < DAYS and node["commitCount"]:
                projects[name][index] += node["commitCount"]
    ranked = sorted(projects, key=lambda name: (-sum(projects[name]), name))
    series = {name: projects[name] for name in ranked[:3]}
    if len(ranked) > 3:
        series["Other"] = [sum(values) for values in zip(*(projects[n] for n in ranked[3:]))]
    return series


def period(start):
    end = start + timedelta(days=DAYS - 1)
    fmt = "%b %-d, %Y" if start.year != end.year else "%b %-d"
    return f"{start:{fmt}} – {end:%b %-d, %Y}"


def render(series, start, dark=False):
    ink, muted, bg, guide = (("#eff5ff", "#a5b4c9", "#141d2b", "#354358") if dark else
                             ("#15233d", "#52647e", "#f3f7fd", "#d3ddec"))
    palette = (["#82a9ff", "#ffad70", "#4ed6b6", "#bd9cf8"] if dark else
               ["#466fed", "#f08642", "#10977e", "#996adc"])
    free = iter(i for i in range(4) if i not in [COLORS.get(n) for n in series])
    colors = {n: palette[COLORS[n] if n in COLORS else next(free)] for n in series}
    days = [sum(s[i] for s in series.values()) for i in range(DAYS)]
    total, active = sum(days), sum(bool(x) for x in days)
    summary = ", ".join(f"{escape(n)} {sum(s)}" for n, s in series.items())
    # Let GitHub set the viewport width. Only the bars and ring scale, so the
    # text stays at GitHub's 14px body and 17.5px heading sizes on small screens.
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="220" role="img">',
        f'<title>{period(start)} · {total} commits to my public projects</title>',
        f'<desc>Each bar represents one day. {summary}</desc>',
        """<style>
text { font: 14px -apple-system, system-ui, "Segoe UI", sans-serif }
.heading { font-size: 17.5px; font-weight: 600 }
.value { font-weight: 600 }
.regular, .compact { display: none }
@media (max-width: 689px) {
  .wide { display: none }
  .regular { display: inline }
}
@media (max-width: 484px) {
  .regular { display: none }
  .compact { display: inline }
}
@media (max-width: 300px) {
  .compact text { font-size: 12px }
  .compact .heading { font-size: 15px }
}
@media (max-width: 269px) {
  .compact .summary { transform: translateX(-68px) }
  .compact .donut { display: none }
}
</style>""",
        f'<rect width="100%" height="220" rx="16" fill="{bg}"/>',
        '<defs><g id="ring" fill="none" stroke-width="16">'
    ]
    if len(series) < 2:
        svg.append(f'<circle r="82" stroke="{next(iter(colors.values()), guide)}"/>')
    else:
        angle = -math.pi / 2
        for name, values in series.items():
            end = angle + 2 * math.pi * sum(values) / total
            gap = min(0.03, (end - angle) / 5)
            a, b = angle + gap, end - gap
            svg.append(f'<path d="M{82*math.cos(a):.2f} {82*math.sin(a):.2f} '
                       f'A82 82 0 {int(b-a>math.pi)} 1 {82*math.cos(b):.2f} '
                       f'{82*math.sin(b):.2f}" stroke="{colors[name]}"/>')
            angle = end
    svg.append('</g>')

    peak = max((max(values) for values in series.values()), default=1)
    for i, (name, values) in enumerate(series.items()):
        svg.append(f'<symbol id="bars{i}" viewBox="0 0 280 36" preserveAspectRatio="none">')
        for j, count in enumerate(values):
            h = max(2, 36 * count / peak) if count else 2
            day = start + timedelta(days=j)
            svg.append(f'<rect x="{2+10*j}" y="{36-h:.2f}" width="6" height="{h:.2f}" '
                       f'rx="3" fill="{colors[name] if count else guide}"><title>{escape(name)} · '
                       f'{day} · {count}</title></rect>')
        svg.append('</symbol>')
    svg.append('</defs>')

    def label(x, y, text, style="", fill=ink, anchor="start", dx=0):
        svg.append(f'<text x="{x}" dx="{dx}" y="{y}" text-anchor="{anchor}" fill="{fill}" '
                   f'class="{style}">{escape(text)}</text>')

    commits = f'{total:,} commit{"s" if total != 1 else ""}'
    activity = f'{active} active day{"s" if active != 1 else ""}'
    # Below 690px the heading spans the whole card. On phones move the
    # summary above the project rows to leave the daily charts enough room.
    for layout, cx, cy, scale, left, top, bars_x, bars_w, pad in [
        ("wide", 119, 110, 1, 246, 50, 51, 40, 30),
        ("regular", 99, 126, .81, 198, 50, 62, 25, 22),
        ("compact", 43, 45, .34, 16, 86, 40, 42, 16),
    ]:
        svg.append(f'<g class="{layout}">')
        svg.append(f'<use class="donut" href="#ring" transform="translate({cx} {cy}) scale({scale})"/>')
        if layout == "compact":
            svg.append('<g class="summary">')
            label(86, 29, "Public projects", "heading")
            label(86, 51, f"{commits} · {activity}", "value")
            label(86, 71, period(start), fill=muted)
            svg.append('</g>')
        else:
            label(left if layout == "wide" else pad, 34, "Public projects", "heading")
            label("100%", 34, period(start), fill=muted, anchor="end", dx=-pad)
            label(cx, cy-4, commits, "heading" if layout == "wide" else "value", anchor="middle")
            label(cx, cy+19, activity, fill=muted, anchor="middle")

        if not series:
            label(left, 143, "No commits in this period", fill=muted)
        for i, (name, values) in enumerate(series.items()):
            spacing = (208 - top) / len(series)
            y = round(top + (i + .5) * spacing)
            height = min(33, round(spacing * .68))
            limit = 10 if layout != "compact" else 8
            shown = name if len(name) <= limit else name[:limit-1] + "…"
            svg.append(f'<circle cx="{left+5}" cy="{y}" r="5" fill="{colors[name]}"/>')
            label(left+18, y+5, shown, "value")
            label("100%", y+5, f"{sum(values):,}", "value", anchor="end", dx=-pad)
            svg.append(f'<use href="#bars{i}" x="{bars_x}%" y="{y-height//2}" '
                       f'width="{bars_w}%" height="{height}"/>')
        svg.append('</g>')
    return "\n".join(svg + ["</svg>", ""])


if __name__ == "__main__":
    end = datetime.now(timezone.utc).date() - timedelta(days=1)
    start = end - timedelta(days=DAYS - 1)
    series = aggregate(fetch(start, end), start)
    for suffix in ("", "-dark"):
        Path(f"assets/activity{suffix}.svg").write_text(render(series, start, bool(suffix)), encoding="utf-8")
