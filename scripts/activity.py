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
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 310" width="840" height="310" role="img">',
        f'<title>{period(start)} · {total} commits to my public projects</title>',
        f'<desc>Each bar represents one day. {summary}</desc>',
        f'<rect width="840" height="310" rx="22" fill="{bg}"/>',
        '<g font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif">'
    ]

    def label(x, y, text, size=20, fill=ink, weight=500, anchor="start"):
        svg.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" fill="{fill}" '
                   f'font-size="{size}" font-weight="{weight}">{escape(text)}</text>')

    # The ring and the daily bars use the same series, colors and order.
    label(158, 147, f"{total:,}", 54 if total < 10000 else 40, weight=700, anchor="middle")
    label(158, 177, "commit" if total == 1 else "commits", 22, ink, 600, "middle")
    label(158, 206, f'{active} active day{"s" if active != 1 else ""}', 18, muted, anchor="middle")
    label(326, 51, "Public projects", 24, weight=700)
    label(800, 51, period(start), 20, muted, anchor="end")
    if not series:
        svg.append(f'<circle cx="158" cy="155" r="110" fill="none" stroke="{guide}" stroke-width="25"/>')
        label(326, 167, "No project commits in this period", 22, muted)
    else:
        peak = max(max(values) for values in series.values())
        row_height = 216 / len(series)
        scale = min(50, row_height - 16) / peak
        angle = -math.pi / 2
        for i, (name, values) in enumerate(series.items()):
            color = colors[name]
            end = angle + 2 * math.pi * sum(values) / total
            gap = min(0.03, (end - angle) / 5) if len(series) > 1 else 0
            if gap:
                a, b = angle + gap, end - gap
                svg.append(f'<path d="M{158+110*math.cos(a):.2f} {155+110*math.sin(a):.2f} '
                           f'A110 110 0 {int(b-a>math.pi)} 1 {158+110*math.cos(b):.2f} '
                           f'{155+110*math.sin(b):.2f}" stroke="{color}" fill="none" stroke-width="25"/>')
            else:
                svg.append(f'<circle cx="158" cy="155" r="110" fill="none" stroke="{color}" stroke-width="25"/>')
            angle = end
            y = round(79 + (i + 0.5) * row_height)
            svg.append(f'<circle cx="335" cy="{y-8}" r="8" fill="{color}"/>')
            shown = name if len(name) <= 12 else name[:11] + "…"
            size = min(23, 165 // len(shown))
            label(357, y, shown, size, weight=600)
            label(801, y, f"{sum(values):,}", 25 if sum(values) < 1000 else 20, weight=700, anchor="end")
            for j, count in enumerate(values):
                h = max(2, count * scale) if count else 3
                day = start + timedelta(days=j)
                svg.append(f'<rect x="{495+8.5*j}" y="{y+13-h:.2f}" width="6" height="{h:.2f}" '
                           f'rx="3" fill="{color if count else guide}"><title>{escape(name)} · '
                           f'{day} · {count}</title></rect>')
    return "\n".join(svg + ["</g></svg>", ""])


if __name__ == "__main__":
    end = datetime.now(timezone.utc).date() - timedelta(days=1)
    start = end - timedelta(days=DAYS - 1)
    series = aggregate(fetch(start, end), start)
    for suffix in ("", "-dark"):
        Path(f"assets/activity{suffix}.svg").write_text(render(series, start, bool(suffix)), encoding="utf-8")
