#!/usr/bin/env python3
"""Generate monochrome ASCII-editorial GitHub activity SVG (isometric 3D calendar,
commit streaks, and 30-day contribution graph) in Portuguese using only stdlib.
"""

import json
import math
import os
import sys
import urllib.request
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "richarddevib07")
OUTPUT_PATH = Path(__file__).resolve().parent.parent / "assets" / "activity.svg"

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
            weekday
          }
        }
      }
    }
  }
}
"""


def fetch_calendar(login: str, token: str) -> dict:
    payload = json.dumps({"query": QUERY, "variables": {"login": login}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "richarddevib07-activity-generator",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data:
        raise RuntimeError(f"GitHub GraphQL error: {data['errors']}")
    return data["data"]["user"]["contributionsCollection"]["contributionCalendar"]


def compute_stats(days: list[dict], total: int) -> dict:
    counts = [d["contributionCount"] for d in days]
    max_day = max(counts) if counts else 0

    best_streak = 0
    run = 0
    for c in counts:
        if c > 0:
            run += 1
            if run > best_streak:
                best_streak = run
        else:
            run = 0

    # Current streak: allow today (UTC) to still be 0 if yesterday had commits
    current_streak = 0
    idx = len(counts) - 1
    if idx >= 0 and counts[idx] == 0:
        idx -= 1
    while idx >= 0 and counts[idx] > 0:
        current_streak += 1
        idx -= 1

    # Average per day over the active window (from first commit to today, fallback 365)
    first_active = next((i for i, c in enumerate(counts) if c > 0), None)
    span_days = (len(counts) - first_active) if first_active is not None else max(1, len(counts))
    avg_day = total / max(1, span_days)

    return {
        "total": total,
        "max_day": max_day,
        "best_streak": best_streak,
        "current_streak": current_streak,
        "avg_day": avg_day,
    }


def monochrome_shade(count: int, max_count: int) -> tuple[str, str, str]:
    """Return (top, left, right) hex colors in the eagle's monochrome palette."""
    if count <= 0:
        return ("#262626", "#1e1e1e", "#171717")
    ratio = count / max(1, max_count)
    if ratio <= 0.25:
        return ("#6e6e6e", "#525252", "#3b3b3b")
    if ratio <= 0.50:
        return ("#a3a3a3", "#7a7a7a", "#5c5c5c")
    if ratio <= 0.75:
        return ("#d4d4d4", "#a3a3a3", "#7a7a7a")
    return ("#f2f2f2", "#c4c4c4", "#949494")


def build_isometric_calendar(weeks: list[dict], max_count: int) -> str:
    # Show the most recent 26 weeks so the isometric ribbon fits cleanly and crisply
    recent_weeks = weeks[-26:]
    # Isometric projection constants
    dx = 10.2
    dy = 5.1
    origin_x = 132.0
    origin_y = 66.0

    elems = []
    # Painter's order: week 0..N-1, weekday 0..6
    for w_idx, week in enumerate(recent_weeks):
        for day in week["contributionDays"]:
            d_idx = day["weekday"]
            c = day["contributionCount"]
            cx = origin_x + (w_idx - d_idx) * dx
            cy = origin_y + (w_idx + d_idx) * dy

            h = 2.5 if c == 0 else (6.0 + 30.0 * (c / max(1, max_count)) ** 0.78)
            top_col, left_col, right_col = monochrome_shade(c, max_count)

            # Diamond half-widths slightly inset for crisp monochrome grid separation
            rx = dx * 0.88
            ry = dy * 0.88

            # Top face (shifted up by h)
            tx, ty = cx, cy - h
            top_pts = (
                f"{tx:.1f},{ty - ry:.1f} "
                f"{tx + rx:.1f},{ty:.1f} "
                f"{tx:.1f},{ty + ry:.1f} "
                f"{tx - rx:.1f},{ty:.1f}"
            )
            # Left face
            left_pts = (
                f"{tx - rx:.1f},{ty:.1f} "
                f"{tx:.1f},{ty + ry:.1f} "
                f"{cx:.1f},{cy + ry:.1f} "
                f"{cx - rx:.1f},{cy:.1f}"
            )
            # Right face
            right_pts = (
                f"{tx + rx:.1f},{ty:.1f} "
                f"{tx:.1f},{ty + ry:.1f} "
                f"{cx:.1f},{cy + ry:.1f} "
                f"{cx + rx:.1f},{cy:.1f}"
            )

            elems.append(f'    <polygon points="{left_pts}" fill="{left_col}"/>')
            elems.append(f'    <polygon points="{right_pts}" fill="{right_col}"/>')
            elems.append(f'    <polygon points="{top_pts}" fill="{top_col}"/>')

    return "\n".join(elems)


def smooth_path(points: list[tuple[float, float]]) -> str:
    """Create a smooth monotonic-clamped cubic Bezier SVG path through points."""
    if not points:
        return ""
    if len(points) == 1:
        return f"M {points[0][0]:.1f} {points[0][1]:.1f}"

    d = [f"M {points[0][0]:.1f} {points[0][1]:.1f}"]
    n = len(points)
    for i in range(n - 1):
        p0 = points[max(0, i - 1)]
        p1 = points[i]
        p2 = points[i + 1]
        p3 = points[min(n - 1, i + 2)]

        c1x = p1[0] + (p2[0] - p0[0]) / 6.0
        c1y = p1[1] + (p2[1] - p0[1]) / 6.0
        c2x = p2[0] - (p3[0] - p1[0]) / 6.0
        c2y = p2[1] - (p3[1] - p1[1]) / 6.0

        # Clamp Y control points to segment bounds to prevent overshoot below 0
        min_y = min(p1[1], p2[1])
        max_y = max(p1[1], p2[1])
        c1y = max(min_y, min(max_y, c1y))
        c2y = max(min_y, min(max_y, c2y))

        d.append(f"C {c1x:.1f} {c1y:.1f}, {c2x:.1f} {c2y:.1f}, {p2[0]:.1f} {p2[1]:.1f}")
    return " ".join(d)


def build_line_graph(last_30: list[dict]) -> str:
    left_x = 76.0
    right_x = 856.0
    top_y = 318.0
    bottom_y = 496.0
    chart_w = right_x - left_x
    chart_h = bottom_y - top_y

    counts = [d["contributionCount"] for d in last_30]
    raw_max = max(counts) if counts else 1
    # Pick a clean Y-axis ceiling divisible by 4 or 5
    if raw_max <= 4:
        y_max = 4
        y_step = 1
    elif raw_max <= 12:
        y_max = int(math.ceil(raw_max / 3.0) * 3)
        y_step = max(2, y_max // 4)
        y_max = y_step * 4
    else:
        y_step = int(math.ceil(raw_max / 5.0 / 5.0) * 5)
        y_max = y_step * 5

    parts = []
    # Horizontal grid lines & Y labels
    y_val = 0
    while y_val <= y_max:
        y = bottom_y - (y_val / y_max) * chart_h
        parts.append(
            f'    <line x1="{left_x:.1f}" y1="{y:.1f}" x2="{right_x:.1f}" y2="{y:.1f}" '
            f'stroke="#2a2a2a" stroke-width="1"/>'
        )
        parts.append(
            f'    <text x="{left_x - 10:.1f}" y="{y + 3.5:.1f}" text-anchor="end" '
            f'font-size="9.5" fill="#888888">{y_val}</text>'
        )
        y_val += y_step

    # Vertical grid lines & X labels (day of month)
    n = len(last_30)
    points = []
    for i, day in enumerate(last_30):
        x = left_x + (i / max(1, n - 1)) * chart_w
        y = bottom_y - (day["contributionCount"] / y_max) * chart_h
        points.append((x, y))

        parts.append(
            f'    <line x1="{x:.1f}" y1="{top_y:.1f}" x2="{x:.1f}" y2="{bottom_y:.1f}" '
            f'stroke="#242424" stroke-width="1"/>'
        )
        day_num = str(int(day["date"].split("-")[2]))
        parts.append(
            f'    <text x="{x:.1f}" y="{bottom_y + 16:.1f}" text-anchor="middle" '
            f'font-size="9" fill="#888888">{day_num}</text>'
        )

    line_d = smooth_path(points)
    area_d = f"{line_d} L {points[-1][0]:.1f} {bottom_y:.1f} L {points[0][0]:.1f} {bottom_y:.1f} Z"

    parts.append(f'    <path d="{area_d}" fill="url(#contribAreaGrad)"/>')
    parts.append(
        f'    <path d="{line_d}" fill="none" stroke="#f0f0f0" stroke-width="2.2" '
        f'stroke-linecap="round" stroke-linejoin="round"/>'
    )

    for x, y in points:
        parts.append(
            f'    <circle cx="{x:.1f}" cy="{y:.1f}" r="3.1" fill="#f2f2f2" '
            f'stroke="#1d1d1d" stroke-width="1.2"/>'
        )

    return "\n".join(parts)


def generate_svg(calendar: dict) -> str:
    weeks = calendar["weeks"]
    days = [d for w in weeks for d in w["contributionDays"]]
    total = calendar["totalContributions"]
    stats = compute_stats(days, total)

    iso_svg = build_isometric_calendar(weeks, stats["max_day"])
    last_30 = days[-30:]
    graph_svg = build_line_graph(last_30)

    avg_str = f"{stats['avg_day']:.2f}".replace(".", ",")
    cur_label = "dia" if stats["current_streak"] == 1 else "dias"
    best_label = "dia" if stats["best_streak"] == 1 else "dias"

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 564" width="900" height="564" role="img" aria-label="Atividade no GitHub de Richard Manoel — Calendário isométrico, sequência de commits e gráfico de contribuições">
  <defs>
    <linearGradient id="contribAreaGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#f2f2f2" stop-opacity="0.20"/>
      <stop offset="100%" stop-color="#f2f2f2" stop-opacity="0.01"/>
    </linearGradient>
  </defs>

  <rect x="0.5" y="0.5" width="899" height="563" rx="8" fill="#1d1d1d" stroke="#2d2d2d" stroke-width="1"/>

  <!-- Top Header Label -->
  <text x="38" y="34" font-family="SFMono-Regular, Consolas, 'Liberation Mono', Menlo, monospace" font-size="9.5" letter-spacing="1.6" fill="#737373">// ATIVIDADE · CALENDÁRIO ISOMÉTRICO (26 SEMANAS)</text>

  <!-- Isometric 3D Monochrome Calendar -->
  <g>
{iso_svg}
  </g>

  <!-- ASCII Scale Legend -->
  <text x="38" y="236" font-family="SFMono-Regular, Consolas, 'Liberation Mono', Menlo, monospace" font-size="9.5" letter-spacing="1.2" fill="#6f6f6f">MENOS   . : - ~ ^ ! 7 ? Y 5 P G B # &amp;   MAIS</text>

  <!-- Right Column: Editorial Monochrome ASCII Stats (Portuguese) -->
  <g font-family="SFMono-Regular, Consolas, 'Liberation Mono', Menlo, monospace">
    <text x="566" y="64" font-size="11.5" font-weight="700" letter-spacing="1.0" fill="#f2f2f2">[#] SEQUÊNCIA DE COMMITS</text>
    <text x="566" y="86" font-size="11" fill="#b8b8b8">  ^  Sequência atual</text>
    <text x="856" y="86" text-anchor="end" font-size="11" font-weight="600" fill="#ededed">{stats["current_streak"]} {cur_label}</text>
    <text x="566" y="106" font-size="11" fill="#b8b8b8">  *  Melhor sequência</text>
    <text x="856" y="106" text-anchor="end" font-size="11" font-weight="600" fill="#ededed">{stats["best_streak"]} {best_label}</text>

    <line x1="566" y1="124" x2="856" y2="124" stroke="#2c2c2c" stroke-width="1"/>

    <text x="566" y="148" font-size="11.5" font-weight="700" letter-spacing="1.0" fill="#f2f2f2">[~] COMMITS POR DIA</text>
    <text x="566" y="170" font-size="11" fill="#b8b8b8">  +  Máximo em um dia</text>
    <text x="856" y="170" text-anchor="end" font-size="11" font-weight="600" fill="#ededed">{stats["max_day"]}</text>
    <text x="566" y="190" font-size="11" fill="#b8b8b8">  =  Média por dia</text>
    <text x="856" y="190" text-anchor="end" font-size="11" font-weight="600" fill="#ededed">~{avg_str}</text>

    <line x1="566" y1="208" x2="856" y2="208" stroke="#2c2c2c" stroke-width="1"/>

    <text x="566" y="232" font-size="10.5" fill="#8f8f8f">[::] TOTAL NO ANO</text>
    <text x="856" y="232" text-anchor="end" font-size="11" font-weight="600" fill="#ededed">{stats["total"]} contribuições</text>
  </g>

  <!-- Editorial Section Divider -->
  <line x1="38" y1="258" x2="862" y2="258" stroke="#2d2d2d" stroke-width="1"/>

  <!-- Bottom Section: 30-Day Contribution Graph -->
  <text x="450" y="290" text-anchor="middle" font-family="'Helvetica Neue', Helvetica, Arial, sans-serif" font-size="14" font-weight="700" letter-spacing="0.3" fill="#f2f2f2">Gráfico de Contribuições de Richard</text>
  <text x="856" y="290" text-anchor="end" font-family="SFMono-Regular, Consolas, 'Liberation Mono', Menlo, monospace" font-size="9.5" letter-spacing="1.4" fill="#737373">ÚLTIMOS 30 DIAS</text>

  <g font-family="SFMono-Regular, Consolas, 'Liberation Mono', Menlo, monospace">
{graph_svg}
  </g>

  <!-- Axis Labels -->
  <text x="26" y="408" text-anchor="middle" transform="rotate(-90 26 408)" font-family="'Helvetica Neue', Helvetica, Arial, sans-serif" font-size="10.5" font-weight="600" letter-spacing="0.6" fill="#9a9a9a">Contribuições</text>
  <text x="466" y="538" text-anchor="middle" font-family="'Helvetica Neue', Helvetica, Arial, sans-serif" font-size="10.5" font-weight="600" letter-spacing="0.6" fill="#9a9a9a">Dias</text>
</svg>
'''


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "--from-json":
        raw = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        calendar = raw["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    else:
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            raise SystemExit("GITHUB_TOKEN environment variable is required")
        calendar = fetch_calendar(USERNAME, token)

    svg = generate_svg(calendar)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(svg, encoding="utf-8")
    print(f"Wrote {OUTPUT_PATH} ({len(svg)} bytes)")


if __name__ == "__main__":
    main()
