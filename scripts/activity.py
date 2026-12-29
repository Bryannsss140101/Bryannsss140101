"""Draws the profile activity panel (assets/activity-*.svg) from the GitHub API.

Usage: GITHUB_TOKEN=... python scripts/activity.py <login>
"""
import json
import math
import os
import sys
import urllib.request
from collections import Counter
from datetime import date

QUERY = """query($login: String!) { user(login: $login) {
  repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
    totalCount
    nodes { languages(first: 20) { edges { size node { name } } } } }
  contributionsCollection { totalCommitContributions
    contributionCalendar { totalContributions
      weeks { contributionDays { date weekday contributionCount } } } } } }"""

# Markup, styles, build files and engine assets are left out of the language chart.
SKIP = {"HTML", "CSS", "CMake", "Batchfile", "Dockerfile", "Procfile", "Wolfram Language", "ShaderLab", "HLSL"}

THEMES = {
    "dark": dict(bg="#0d1117", line="#30363d", fg="#e6edf3", muted="#8b949e", empty="#1c232c",
                 levels=["#1f4b80", "#2f6fbe", "#4493f8", "#9ecbff"]),
    "light": dict(bg="#ffffff", line="#d1d9e0", fg="#1f2328", muted="#59636e", empty="#e9eef3",
                  levels=["#a8d1fb", "#5aa7f2", "#0969da", "#0a3f86"]),
}
W, H = 1200, 600
A, B = 16, 8          # half width and half height of an isometric cell
X0, Y0 = 176, 92      # screen position of the first cell
MAX_BAR = 96


def fetch(login):
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "User-Agent": "profile-activity"})
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.load(response)
    if payload.get("errors"):
        sys.exit(f"GitHub API error: {payload['errors']}")
    return payload["data"]["user"]


def shade(color, factor):
    return "#" + "".join(f"{round(int(color[i:i + 2], 16) * factor):02x}" for i in (1, 3, 5))


def project(week, day, height=0.0):
    return X0 + (week - day) * A, Y0 + (week + day) * B - height


def polygon(points, fill):
    return f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in points)}" fill="{fill}"/>'


def bar(week, day, height, color):
    g = 0.08  # gap between cells
    w0, w1, d0, d1 = week + g, week + 1 - g, day + g, day + 1 - g
    top = [project(w, d, height) for w, d in ((w0, d0), (w1, d0), (w1, d1), (w0, d1))]
    faces = []
    if height:
        faces.append(polygon([top[3], top[2], project(w1, d1), project(w0, d1)], shade(color, 0.72)))
        faces.append(polygon([top[1], top[2], project(w1, d1), project(w1, d0)], shade(color, 0.55)))
    return "".join(faces) + polygon(top, color)


def text(x, y, value, size, fill, extra=""):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" {extra}>{value}</text>'


def render(user, theme):
    contributions = user["contributionsCollection"]
    calendar = contributions["contributionCalendar"]
    cells = [(w, d["weekday"], d["contributionCount"], date.fromisoformat(d["date"]))
             for w, week in enumerate(calendar["weeks"]) for d in week["contributionDays"]]
    peak = max(c[2] for c in cells) or 1
    fg, muted = theme["fg"], theme["muted"]
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" role="img" '
        f'aria-label="{calendar["totalContributions"]} contributions in the last year">',
        f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="12" fill="{theme["bg"]}" stroke="{theme["line"]}"/>',
        '<g font-family="Segoe UI, -apple-system, Helvetica, Arial, sans-serif">',
    ]

    for week, day, count, _ in sorted(cells, key=lambda c: (c[0] + c[1], c[0])):
        scale = math.sqrt(count / peak)
        color = theme["levels"][min(3, int(scale * 4))] if count else theme["empty"]
        out.append(bar(week, day, 8 + scale * (MAX_BAR - 8) if count else 0, color))

    seen = set()
    for week, _, _, when in cells:
        if when.day <= 7 and (when.year, when.month) not in seen and week < 52:
            seen.add((when.year, when.month))
            x, y = project(week + 0.5, 7.5)
            out.append(text(x, y + 12, when.strftime("%b"), 14, muted, 'text-anchor="end"'))

    stats = [(calendar["totalContributions"], "contributions, last year"),
             (contributions["totalCommitContributions"], "public commits, last year"),
             (user["repositories"]["totalCount"], "public repositories"),
             (peak, "contributions on best day")]
    for i, (value, label) in enumerate(stats):
        x, y = 720 + (i % 2) * 220, 84 + (i // 2) * 92
        out.append(text(x, y, value, 38, fg, 'font-weight="600"'))
        out.append(text(x, y + 26, label, 16, muted))

    sizes = Counter()
    for repo in user["repositories"]["nodes"]:
        for edge in repo["languages"]["edges"]:
            if edge["node"]["name"] not in SKIP:
                sizes[edge["node"]["name"]] += edge["size"]
    total = sum(sizes.values()) or 1
    top = sizes.most_common(5)
    y = 414
    out.append(text(64, y, "Code by language", 18, fg, 'font-weight="600"'))
    for i, (name, size) in enumerate(top):
        row = y + 32 + i * 28
        out.append(text(64, row, name, 16, fg))
        out.append(f'<rect x="164" y="{row - 10}" width="170" height="8" rx="4" fill="{theme["empty"]}"/>')
        out.append(f'<rect x="164" y="{row - 10}" width="{max(8, 170 * size / top[0][1]):.1f}" height="8" rx="4" '
                   f'fill="{theme["levels"][2]}"/>')
        out.append(text(346, row, f"{100 * size / total:.0f}%", 16, muted))
    out.append("</g></svg>\n")
    return "\n".join(out)


if __name__ == "__main__":
    data = fetch(sys.argv[1])
    os.makedirs("assets", exist_ok=True)
    for name, theme in THEMES.items():
        with open(f"assets/activity-{name}.svg", "w", encoding="utf-8", newline="\n") as file:
            file.write(render(data, theme))
