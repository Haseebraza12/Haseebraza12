#!/usr/bin/env python3
"""Refresh the profile README repository directory and real-time SVG cards."""

from __future__ import annotations

import collections
import datetime as dt
import html
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

try:
    from scripts.vector_text import text_to_svg_path
except Exception:  # pragma: no cover - fallback when fontTools is absent
    text_to_svg_path = None  # type: ignore[assignment]

START_MARKER = "<!-- REPOSITORY_DASHBOARD:START -->"
END_MARKER = "<!-- REPOSITORY_DASHBOARD:END -->"
API_PAGE_SIZE = 100

FONTS_DIR = Path(__file__).resolve().parent / "fonts"
SG_BOLD = FONTS_DIR / "SpaceGrotesk-Bold.ttf"
SG_MED = FONTS_DIR / "SpaceGrotesk-Medium.ttf"

LANGUAGE_PALETTE = [
    "#A95436",  # Copper
    "#191816",  # Ink
    "#4D7C5D",  # Sage
    "#C69249",  # Ochre
    "#5B7080",  # Slate
    "#D69768",  # Warm amber
    "#9E9488",  # Stone
]


def _svg_text(
    text: str,
    *,
    x: float,
    y: float,
    size: float,
    fill: str,
    bold: bool = False,
    align: str = "left",
    letter_spacing: float = 0.0,
) -> str:
    """Render text as a vectorized Google Font <path> when available, else <text>."""
    font_file = SG_BOLD if bold else SG_MED
    if text_to_svg_path is not None and font_file.exists():
        path_el, _ = text_to_svg_path(
            text,
            str(font_file),
            size,
            x,
            y,
            fill=fill,
            letter_spacing=letter_spacing,
            align=align,
        )
        if path_el:
            return path_el

    anchor = {"left": "start", "center": "middle", "right": "end"}[align]
    weight = "700" if bold else "500"
    return (
        f'<text x="{x}" y="{y}" text-anchor="{anchor}" fill="{fill}" '
        f'font-family="\'Space Grotesk\', -apple-system, BlinkMacSystemFont, \'Segoe UI\', sans-serif" '
        f'font-size="{size}" font-weight="{weight}">{html.escape(text)}</text>'
    )


def _github_get_json(url: str, token: str | None) -> Any:
    """Perform an authenticated or public GitHub REST API GET request."""
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "profile-repository-dashboard",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"GitHub API request failed with HTTP {error.code}.") from error
    except urllib.error.URLError as error:
        raise RuntimeError("Could not reach the GitHub API.") from error


def fetch_repositories(
    token: str | None,
    owner: str,
    *,
    include_private: bool = True,
) -> list[dict[str, Any]]:
    """Fetch repositories owned by the target account."""
    repositories: list[dict[str, Any]] = []
    page = 1

    while True:
        if include_private and token:
            query = urllib.parse.urlencode(
                {
                    "affiliation": "owner",
                    "per_page": API_PAGE_SIZE,
                    "page": page,
                    "visibility": "all",
                }
            )
            endpoint = f"https://api.github.com/user/repos?{query}"
        else:
            query = urllib.parse.urlencode(
                {
                    "type": "owner",
                    "per_page": API_PAGE_SIZE,
                    "page": page,
                }
            )
            endpoint = f"https://api.github.com/users/{urllib.parse.quote(owner)}/repos?{query}"

        page_repositories = _github_get_json(endpoint, token)
        if not isinstance(page_repositories, list):
            raise RuntimeError("GitHub API returned an unexpected repository list.")

        repositories.extend(
            repository
            for repository in page_repositories
            if repository.get("owner", {}).get("login", "").casefold() == owner.casefold()
        )
        if len(page_repositories) < API_PAGE_SIZE:
            break
        page += 1

    return repositories


def fetch_user_profile(token: str | None, owner: str) -> dict[str, Any]:
    """Fetch public GitHub user profile metadata (followers, public repos, etc.)."""
    url = f"https://api.github.com/users/{urllib.parse.quote(owner)}"
    data = _github_get_json(url, token)
    return data if isinstance(data, dict) else {}


def fetch_contribution_days(
    token: str | None,
    owner: str,
    repositories: list[dict[str, Any]],
) -> tuple[int, list[tuple[str, int]]]:
    """Fetch daily contribution counts via GraphQL, falling back to repo push dates."""
    if token:
        query = """
        query($login: String!) {
          user(login: $login) {
            contributionsCollection {
              contributionCalendar {
                totalContributions
                weeks {
                  contributionDays {
                    date
                    contributionCount
                  }
                }
              }
            }
          }
        }
        """
        payload = json.dumps({"query": query, "variables": {"login": owner}}).encode("utf-8")
        request = urllib.request.Request(
            "https://api.github.com/graphql",
            data=payload,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": "profile-repository-dashboard",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                result = json.load(response)
            calendar = (
                result.get("data", {})
                .get("user", {})
                .get("contributionsCollection", {})
                .get("contributionCalendar", {})
            )
            days: list[tuple[str, int]] = []
            for week in calendar.get("weeks", []):
                for day in week.get("contributionDays", []):
                    days.append((str(day["date"]), int(day["contributionCount"])))
            if days:
                return int(calendar.get("totalContributions") or sum(c for _, c in days)), days
        except Exception:
            pass

    # Fallback: derive recent activity buckets from repository pushed_at timestamps
    today = dt.datetime.now(dt.timezone.utc).date()
    counts: collections.Counter[str] = collections.Counter()
    for repo in repositories:
        pushed = str(repo.get("pushed_at") or "")[:10]
        if pushed:
            counts[pushed] += 1
    days = []
    for offset in range(29, -1, -1):
        day_str = (today - dt.timedelta(days=offset)).isoformat()
        days.append((day_str, counts.get(day_str, 0)))
    return sum(c for _, c in days), days


def _cell(value: Any) -> str:
    text = str(value or "—").replace("\r", " ").replace("\n", " ")
    return html.escape(text, quote=False).replace("|", "&#124;")


def _repo_url(repository: dict[str, Any], owner: str) -> str:
    name = str(repository.get("name", ""))
    url = str(repository.get("html_url", ""))
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.netloc != "github.com":
        raise RuntimeError(f"Unexpected repository URL for {name!r}.")
    expected_prefix = f"/{owner}/"
    if not parsed.path.startswith(expected_prefix):
        raise RuntimeError(f"Repository URL is outside the configured owner: {name!r}.")
    return url


def _render_table(repositories: list[dict[str, Any]], owner: str) -> str:
    rows = [
        "| Repository | Language | Description |",
        "| --- | --- | --- |",
    ]
    for repository in sorted(repositories, key=lambda item: item["name"].casefold()):
        name = _cell(repository["name"])
        url = _repo_url(repository, owner)
        language = _cell(repository.get("language"))
        description = _cell(repository.get("description"))
        rows.append(f"| [{name}]({url}) | {language} | {description} |")
    return "\n".join(rows)


def render_dashboard(repositories: list[dict[str, Any]], owner: str) -> str:
    """Render the collapsible public/private repository directory markdown."""
    public = [repository for repository in repositories if not repository.get("private")]
    private = [repository for repository in repositories if repository.get("private")]
    total = len(public) + len(private)
    sections = [
        f"**{total} repositories** &nbsp;·&nbsp; {len(public)} public &nbsp;·&nbsp; {len(private)} private",
        "",
        "<details>",
        f"<summary>Public repositories ({len(public)})</summary>",
        "",
        _render_table(public, owner),
        "",
        "</details>",
    ]
    if private:
        sections.extend(
            [
                "",
                "<details>",
                f"<summary>Private repositories ({len(private)}; names and metadata are public)</summary>",
                "",
                _render_table(private, owner),
                "",
                "</details>",
            ]
        )
    return "\n".join(sections)


def summarize_repositories(
    repositories: list[dict[str, Any]],
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute aggregate repository and language metrics for SVG stat cards."""
    public_count = sum(1 for repo in repositories if not repo.get("private"))
    private_count = sum(1 for repo in repositories if repo.get("private"))
    total_stars = sum(int(repo.get("stargazers_count") or 0) for repo in repositories)
    total_forks = sum(int(repo.get("forks_count") or 0) for repo in repositories)
    lang_counts = collections.Counter(
        str(repo["language"]).strip()
        for repo in repositories
        if repo.get("language") and str(repo["language"]).strip() not in {"—", "-"}
    )
    followers = int((profile or {}).get("followers") or 0)

    return {
        "total_repos": len(repositories),
        "public_repos": public_count,
        "private_repos": private_count,
        "total_stars": total_stars,
        "total_forks": total_forks,
        "followers": followers,
        "languages": lang_counts.most_common(),
        "language_count": len(lang_counts),
    }


def render_stats_svg(
    summary: dict[str, Any],
    owner: str,
    *,
    synced_at: str | None = None,
) -> str:
    """Render an off-white GitHub Overview SVG card from repository metrics."""
    stamp = synced_at or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    top_lang = summary["languages"][0][0] if summary["languages"] else "Mixed"
    metrics = [
        ("TOTAL REPOS", str(summary["total_repos"]), f"{summary['public_repos']} public · {summary['private_repos']} private"),
        ("STARS EARNED", str(summary["total_stars"]), f"{summary['total_forks']} forks"),
        ("LANGUAGES", str(summary["language_count"]), f"Top: {top_lang}"),
        ("FOLLOWERS", str(summary["followers"]), f"@{owner}"),
    ]

    tiles = []
    coords = [(28, 70), (298, 70), (28, 138), (298, 138)]
    for (x, y), (label, value, sub) in zip(coords, metrics):
        tiles.append(
            f'  <rect x="{x}" y="{y}" width="254" height="56" rx="10" fill="#F2ECE2" stroke="#E2D9CB" stroke-width="1"/>\n'
            f'  {_svg_text(label, x=x + 14, y=y + 21, size=10.5, fill="#77685A", bold=True, letter_spacing=0.6)}\n'
            f'  {_svg_text(value, x=x + 240, y=y + 26, size=22, fill="#191816", bold=True, align="right")}\n'
            f'  {_svg_text(sub, x=x + 14, y=y + 43, size=12, fill="#51483F")}'
        )

    header_title = _svg_text("GitHub Overview", x=42, y=42, size=17, fill="#191816", bold=True)
    footer_note = _svg_text(f"Updated {stamp}", x=28, y=216, size=11, fill="#77685A")

    return "\n".join(
        [
            '<svg xmlns="http://www.w3.org/2000/svg" width="580" height="234" viewBox="0 0 580 234" role="img" aria-labelledby="stats-title">',
            f'  <title id="stats-title">{html.escape(owner)} — GitHub Overview</title>',
            '  <rect x="1" y="1" width="578" height="232" rx="16" fill="#FAF7F2" stroke="#E2D9CB" stroke-width="1.5"/>',
            '  <rect x="28" y="24" width="4" height="22" rx="2" fill="#A95436"/>',
            f"  {header_title}",
            *tiles,
            f"  {footer_note}",
            "</svg>",
        ]
    )


def render_languages_svg(
    summary: dict[str, Any],
    owner: str,
    *,
    synced_at: str | None = None,
) -> str:
    """Render an off-white Language Breakdown SVG card from repository counts."""
    stamp = synced_at or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    languages: list[tuple[str, int]] = summary["languages"]
    total = sum(count for _, count in languages) or 1

    top_items = languages[:5]
    other_count = sum(count for _, count in languages[5:])
    display_items = list(top_items)
    if other_count > 0:
        display_items.append(("Other", other_count))

    bar_x = 28
    bar_w = 524
    bar_segments = []
    cursor_x = float(bar_x)
    for idx, (_name, count) in enumerate(display_items):
        color = LANGUAGE_PALETTE[idx % len(LANGUAGE_PALETTE)]
        seg_w = (count / total) * bar_w
        if idx == len(display_items) - 1:
            seg_w = max(0.0, (bar_x + bar_w) - cursor_x)
        bar_segments.append(
            f'    <rect x="{cursor_x:.2f}" y="70" width="{seg_w:.2f}" height="14" fill="{color}"/>'
        )
        cursor_x += seg_w

    legend_nodes = []
    for idx, (name, count) in enumerate(display_items):
        color = LANGUAGE_PALETTE[idx % len(LANGUAGE_PALETTE)]
        col = idx % 2
        row = idx // 2
        lx = 28 + col * 268
        ly = 114 + row * 28
        pct = (count / total) * 100.0
        legend_nodes.append(
            f'  <circle cx="{lx + 6}" cy="{ly - 4}" r="5" fill="{color}"/>\n'
            f'  {_svg_text(name, x=lx + 20, y=ly, size=13, fill="#191816", bold=True)}\n'
            f'  {_svg_text(f"{count} ({pct:.1f}%)", x=lx + 248, y=ly, size=12, fill="#77685A", align="right")}'
        )

    header_title = _svg_text("Language Footprint", x=42, y=42, size=17, fill="#191816", bold=True)
    right_count = _svg_text(f"{total} typed repos", x=552, y=42, size=12, fill="#77685A", align="right")
    footer_note = _svg_text(f"Updated {stamp} · Owned repositories", x=28, y=216, size=11, fill="#77685A")

    return "\n".join(
        [
            '<svg xmlns="http://www.w3.org/2000/svg" width="580" height="234" viewBox="0 0 580 234" role="img" aria-labelledby="lang-title">',
            f'  <title id="lang-title">{html.escape(owner)} — Language Distribution</title>',
            '  <defs>',
            '    <clipPath id="bar-clip">',
            '      <rect x="28" y="70" width="524" height="14" rx="7"/>',
            '    </clipPath>',
            '  </defs>',
            '  <rect x="1" y="1" width="578" height="232" rx="16" fill="#FAF7F2" stroke="#E2D9CB" stroke-width="1.5"/>',
            '  <rect x="28" y="24" width="4" height="22" rx="2" fill="#A95436"/>',
            f"  {header_title}",
            f"  {right_count}",
            '  <rect x="28" y="70" width="524" height="14" rx="7" fill="#EFE7DA"/>',
            '  <g clip-path="url(#bar-clip)">',
            *bar_segments,
            "  </g>",
            *legend_nodes,
            f"  {footer_note}",
            "</svg>",
        ]
    )


def render_activity_graph_svg(
    days: list[tuple[str, int]],
    owner: str,
    *,
    synced_at: str | None = None,
) -> str:
    """Render an off-white 30-day Contribution Pulse area chart SVG."""
    recent = days[-30:] if len(days) >= 30 else days
    if not recent:
        recent = [("2026-12-06", 0)]

    max_val = max((c for _, c in recent), default=1)
    y_max = max(max_val, 4)
    total_30 = sum(c for _, c in recent)
    peak_day, peak_val = max(recent, key=lambda item: item[1])

    gx, gy = 56, 68
    gw, gh = 1104, 114
    n = len(recent)
    step_x = gw / max(n - 1, 1)

    pts: list[tuple[float, float, str, int]] = []
    for idx, (day_str, count) in enumerate(recent):
        px = gx + idx * step_x
        py = gy + gh - (count / y_max) * gh
        pts.append((px, py, day_str, count))

    line_coords = " ".join(f"{px:.2f},{py:.2f}" for px, py, _, _ in pts)
    area_coords = (
        f"{pts[0][0]:.2f},{gy + gh} "
        + line_coords
        + f" {pts[-1][0]:.2f},{gy + gh}"
    )

    grid_lines = []
    for frac in (0.0, 0.5, 1.0):
        ly = gy + gh * frac
        val = round(y_max * (1.0 - frac))
        grid_lines.append(
            f'  <line x1="{gx}" y1="{ly:.1f}" x2="{gx + gw}" y2="{ly:.1f}" stroke="#E2D9CB" stroke-width="1" stroke-dasharray="4 4"/>\n'
            f'  {_svg_text(str(val), x=gx - 12, y=ly + 4, size=11, fill="#77685A", align="right")}'
        )

    dots = []
    for px, py, day_str, count in pts:
        r = "4.5" if count == peak_val and peak_val > 0 else "3"
        dot_fill = "#A95436" if count == peak_val and peak_val > 0 else "#191816"
        dots.append(f'  <circle cx="{px:.2f}" cy="{py:.2f}" r="{r}" fill="{dot_fill}" stroke="#FAF7F2" stroke-width="1.5"/>')

    date_labels = []
    for idx in (0, len(pts) // 2, len(pts) - 1):
        px, _, day_str, _ = pts[idx]
        align = "left" if idx == 0 else ("right" if idx == len(pts) - 1 else "middle")
        anchor = "left" if align == "left" else ("right" if align == "right" else "center")
        date_labels.append(_svg_text(day_str, x=px, y=206, size=11, fill="#77685A", align=anchor))

    title = _svg_text("30-Day Contribution Pulse", x=42, y=40, size=17, fill="#191816", bold=True)
    summary_txt = _svg_text(
        f"{total_30} contributions  ·  Peak: {peak_val} on {peak_day}",
        x=1160,
        y=40,
        size=13,
        fill="#A95436",
        bold=True,
        align="right",
    )

    return "\n".join(
        [
            '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="226" viewBox="0 0 1200 226" role="img" aria-labelledby="pulse-title">',
            f'  <title id="pulse-title">{html.escape(owner)} — 30-Day Contribution Pulse</title>',
            '  <defs>',
            '    <linearGradient id="pulse-area" x1="0" y1="0" x2="0" y2="1">',
            '      <stop offset="0%" stop-color="#D69768" stop-opacity="0.45"/>',
            '      <stop offset="100%" stop-color="#FAF7F2" stop-opacity="0.02"/>',
            '    </linearGradient>',
            '  </defs>',
            '  <rect x="1" y="1" width="1198" height="224" rx="16" fill="#FAF7F2" stroke="#E2D9CB" stroke-width="1.5"/>',
            '  <rect x="26" y="22" width="4" height="22" rx="2" fill="#A95436"/>',
            f"  {title}",
            f"  {summary_txt}",
            *grid_lines,
            f'  <polygon points="{area_coords}" fill="url(#pulse-area)"/>',
            f'  <polyline points="{line_coords}" fill="none" stroke="#A95436" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>',
            *dots,
            *date_labels,
            "</svg>",
        ]
    )


def _dino_pixel_art() -> str:
    """Return crisp Chrome-style pixel T-Rex SVG positioned with feet on y=0."""
    # Coordinates relative to Dino origin at (110, 186) where y=0 is ground
    body = [
        # Head & snout
        (16, -44, 18, 12),
        (14, -42, 22, 10),
        (22, -32, 12, 4),
        # Neck & torso
        (12, -32, 12, 14),
        (6, -24, 18, 14),
        (2, -18, 18, 10),
        # Tail
        (0, -24, 4, 10),
        (-4, -28, 5, 8),
        # Tiny arm
        (24, -22, 5, 3),
        (27, -20, 2, 3),
    ]
    rects = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#191816"/>' for x, y, w, h in body]
    # Eye + copper bandana scarf
    rects.append('<rect x="20" y="-40" width="3" height="3" fill="#FAF7F2"/>')
    rects.append('<rect x="12" y="-31" width="12" height="3" fill="#A95436"/>')
    rects.append('<rect x="8" y="-29" width="5" height="3" fill="#A95436"/>')

    # Animated alternating running legs
    legs = """
      <g>
        <animate attributeName="opacity" values="1;0;1" keyTimes="0;0.5;1" dur="0.28s" calcMode="discrete" repeatCount="indefinite"/>
        <rect x="8" y="-10" width="4" height="10" fill="#191816"/>
        <rect x="8" y="-2" width="6" height="2" fill="#191816"/>
        <rect x="17" y="-10" width="4" height="6" fill="#191816"/>
      </g>
      <g opacity="0">
        <animate attributeName="opacity" values="0;1;0" keyTimes="0;0.5;1" dur="0.28s" calcMode="discrete" repeatCount="indefinite"/>
        <rect x="8" y="-10" width="4" height="6" fill="#191816"/>
        <rect x="17" y="-10" width="4" height="10" fill="#191816"/>
        <rect x="17" y="-2" width="6" height="2" fill="#191816"/>
      </g>
    """
    return "\n".join(rects) + legs


def _commit_obstacle_art(commits: int, label: str, idx: int) -> str:
    """Render a commit-stack cactus obstacle whose height scales with commit count."""
    colors = ["#A95436", "#191816", "#C69249", "#4D7C5D"]
    accent = colors[idx % len(colors)]
    blocks = max(2, min(5, 2 + (commits // 5)))
    h = blocks * 9 + 6

    parts = [
        # Central commit trunk
        f'<rect x="-5" y="{-h}" width="10" height="{h}" rx="1.5" fill="{accent}"/>',
        # Side commit branches
        f'<rect x="-13" y="{-h + 8}" width="8" height="5" rx="1" fill="{accent}"/>',
        f'<rect x="-13" y="{-h + 2}" width="5" height="10" rx="1" fill="{accent}"/>',
        f'<rect x="5" y="{-h + 12}" width="8" height="5" rx="1" fill="{accent}"/>',
        f'<rect x="8" y="{-h + 5}" width="5" height="11" rx="1" fill="{accent}"/>',
    ]
    # Contribution cell dots inside trunk
    for b in range(blocks):
        parts.append(f'<rect x="-2" y="{-h + 4 + b * 9}" width="4" height="4" fill="#FAF7F2" opacity="0.85"/>')

    badge = _svg_text(label, x=0, y=-h - 7, size=10.5, fill="#51483F", bold=True, align="center")
    return "\n".join(parts) + "\n" + badge


def render_dino_commits_svg(
    days: list[tuple[str, int]],
    summary: dict[str, Any],
    owner: str,
    total_contributions: int = 0,
) -> str:
    """Render an animated Chrome-Dino style SVG jumping over real commit obstacles."""
    # Highlight the top 4 active commit days in chronological order
    non_zero = [(d, c) for d, c in days if c > 0]
    obstacles_data: list[tuple[int, str]] = []
    if non_zero:
        top_days = sorted(sorted(non_zero, key=lambda x: (-x[1], x[0]))[:4], key=lambda x: x[0])
        for _d, c in top_days:
            obstacles_data.append((c, f"{c}c"))
    while len(obstacles_data) < 4:
        top_langs = summary.get("languages") or [("Code", 1)]
        lang_name, cnt = top_langs[len(obstacles_data) % len(top_langs)]
        short = lang_name[:4].upper()
        obstacles_data.append((cnt, f"{short}:{cnt}"))

    # 4 obstacles synchronized over a 12s cycle with Dino jumping every 3s at t = 1.5s
    # Travel across [-100, 1260] (span = 1360px, velocity = 113.333 px/s)
    obstacle_nodes = []
    for k, (commits, label) in enumerate(obstacles_data):
        t_hit = 1.5 + 3.0 * k
        x0 = 132.0 + 113.3333 * t_hit
        while x0 >= 1260.0:
            x0 -= 1360.0

        t_left = (x0 + 100.0) / 1360.0
        t_wrap = min(0.998, t_left + 0.001)
        art = _commit_obstacle_art(commits, label, k)
        obstacle_nodes.append(
            f'    <g transform="translate({x0:.1f} 186)">\n'
            f'      <animateTransform attributeName="transform" type="translate" '
            f'values="{x0:.1f} 186;-100 186;1260 186;{x0:.1f} 186" '
            f'keyTimes="0;{t_left:.4f};{t_wrap:.4f};1" dur="12s" repeatCount="indefinite"/>\n'
            f"      {art}\n"
            f"    </g>"
        )

    title = _svg_text("Commit Runner", x=42, y=38, size=16, fill="#191816", bold=True)
    score_str = f"HI {summary['total_repos']:04d} REPOS   {total_contributions:05d} COMMITS"
    score_hud = _svg_text(score_str, x=1158, y=38, size=13, fill="#A95436", bold=True, align="right")

    # Seamless scrolling ground dashes
    ground_ticks = []
    for i in range(0, 1496, 68):
        w = 14 if i % 136 == 0 else 6
        ground_ticks.append(f'<rect x="{i}" y="192" width="{w}" height="2" rx="1" fill="#C9BFB0"/>')

    # Seamless looping clouds (600px repeat period)
    clouds = []
    for cx in (140, 480, 740, 1080, 1340, 1680):
        cy = 64 if (cx // 100) % 2 == 1 else 80
        clouds.append(f'<rect x="{cx}" y="{cy}" width="56" height="9" rx="4.5"/>')
        clouds.append(f'<rect x="{cx + 14}" y="{cy - 6}" width="28" height="7" rx="3.5"/>')

    dino = _dino_pixel_art()

    return "\n".join(
        [
            '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="222" viewBox="0 0 1200 222" role="img" aria-labelledby="dino-title">',
            f'  <title id="dino-title">{html.escape(owner)} — Commit Runner Dino Game</title>',
            '  <defs>',
            '    <clipPath id="dino-clip">',
            '      <rect x="2" y="2" width="1196" height="218" rx="15"/>',
            '    </clipPath>',
            '  </defs>',
            '  <rect x="1" y="1" width="1198" height="220" rx="16" fill="#FAF7F2" stroke="#E2D9CB" stroke-width="1.5"/>',
            '  <rect x="26" y="20" width="4" height="22" rx="2" fill="#A95436"/>',
            f"  {title}",
            f"  {score_hud}",
            '  <g clip-path="url(#dino-clip)">',
            '    <!-- Seamless warm paper clouds -->',
            '    <g fill="#EFE7DA">',
            '      <animateTransform attributeName="transform" type="translate" from="0 0" to="-600 0" dur="18s" repeatCount="indefinite"/>',
            f'      {"".join(clouds)}',
            '    </g>',
            '    <!-- Pixel Pterodactyl gliding overhead -->',
            '    <g transform="translate(880 84)" fill="#77685A">',
            '      <g>',
            '        <animateTransform attributeName="transform" type="translate" from="360 0" to="-960 0" dur="14s" repeatCount="indefinite"/>',
            '        <rect x="0" y="4" width="16" height="4"/>',
            '        <rect x="-4" y="2" width="6" height="3"/>',
            '        <rect x="4" y="-3" width="6" height="7"/>',
            '        <rect x="14" y="5" width="6" height="2"/>',
            '      </g>',
            '    </g>',
            '    <!-- Ground horizon -->',
            '    <line x1="24" y1="186" x2="1176" y2="186" stroke="#191816" stroke-width="1.5"/>',
            '    <g>',
            '      <animateTransform attributeName="transform" type="translate" from="0 0" to="-136 0" dur="1.2s" repeatCount="indefinite"/>',
            f'      {"".join(ground_ticks)}',
            '    </g>',
            '    <!-- Scrolling commit obstacles -->',
            *obstacle_nodes,
            '    <!-- Jumping Dino synchronized every 3s -->',
            '    <g transform="translate(110 186)">',
            '      <g>',
            '        <animateTransform attributeName="transform" type="translate" values="0 0;0 0;0 -68;0 0;0 0" keyTimes="0;0.37;0.50;0.63;1" keySplines="0 0 1 1;0.2 0.8 0.3 1;0.7 0 0.8 0.2;0 0 1 1" calcMode="spline" dur="3s" repeatCount="indefinite"/>',
            f"        {dino}",
            '      </g>',
            '    </g>',
            '  </g>',
            "</svg>",
        ]
    )


def update_readme(readme_path: Path, dashboard: str) -> None:
    """Replace the marked repository dashboard section in README.md."""
    readme = readme_path.read_text(encoding="utf-8")
    start = readme.find(START_MARKER)
    end = readme.find(END_MARKER)
    if start < 0 or end < 0 or end <= start:
        raise RuntimeError("README dashboard markers are missing or out of order.")
    content_start = start + len(START_MARKER)
    updated = readme[:content_start] + "\n" + dashboard + "\n" + readme[end:]
    readme_path.write_text(updated, encoding="utf-8")


def main() -> int:
    """Fetch GitHub repositories/contributions and update README plus SVG cards."""
    profile_token = os.environ.get("PROFILE_REPOS_TOKEN")
    fallback_token = os.environ.get("GITHUB_TOKEN")
    token = profile_token or fallback_token
    owner = os.environ.get("PROFILE_OWNER")
    if not owner:
        print("PROFILE_OWNER is required.", file=sys.stderr)
        return 1

    root = Path(__file__).resolve().parents[1]
    readme_path = root / "README.md"
    assets_dir = root / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    try:
        repositories = fetch_repositories(
            token,
            owner,
            include_private=bool(profile_token),
        )
        if not repositories:
            raise RuntimeError(f"No repositories owned by {owner!r} were returned.")
        profile = fetch_user_profile(token, owner)
        total_contribs, days = fetch_contribution_days(token, owner, repositories)
        update_readme(readme_path, render_dashboard(repositories, owner))

        summary = summarize_repositories(repositories, profile)
        (assets_dir / "stats-card.svg").write_text(
            render_stats_svg(summary, owner), encoding="utf-8"
        )
        (assets_dir / "languages-card.svg").write_text(
            render_languages_svg(summary, owner), encoding="utf-8"
        )
        (assets_dir / "activity-graph.svg").write_text(
            render_activity_graph_svg(days, owner), encoding="utf-8"
        )
        (assets_dir / "dino-commits.svg").write_text(
            render_dino_commits_svg(days, summary, owner, total_contribs), encoding="utf-8"
        )
    except (OSError, RuntimeError) as error:
        print(f"Dashboard update failed: {error}", file=sys.stderr)
        return 1

    print(
        f"Updated README and SVG cards with {len(repositories)} owned repositories."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
