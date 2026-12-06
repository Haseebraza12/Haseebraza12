#!/usr/bin/env python3
"""Refresh the profile README repository directory and real-time SVG stat cards."""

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

START_MARKER = "<!-- REPOSITORY_DASHBOARD:START -->"
END_MARKER = "<!-- REPOSITORY_DASHBOARD:END -->"
API_PAGE_SIZE = 100

# Warm editorial palette matching the off-white profile theme
LANGUAGE_PALETTE = [
    "#A95436",  # Copper
    "#2A2622",  # Charcoal ink
    "#4D7C5D",  # Sage
    "#C69249",  # Ochre
    "#5B7080",  # Slate blue
    "#D69768",  # Warm amber
    "#9E9488",  # Stone (Other)
]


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
    """Fetch repositories owned by the target account.

    Uses `/user/repos` when `include_private` is enabled and a token is provided,
    otherwise falls back to public `/users/{owner}/repos`.
    """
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
        ("STARS EARNED", str(summary["total_stars"]), f"{summary['total_forks']} repository forks"),
        ("LANGUAGES", str(summary["language_count"]), f"Top: {top_lang}"),
        ("FOLLOWERS", str(summary["followers"]), f"@{owner}"),
    ]

    tiles = []
    coords = [(28, 72), (298, 72), (28, 138), (298, 138)]
    for (x, y), (label, value, sub) in zip(coords, metrics):
        tiles.append(
            f'  <rect x="{x}" y="{y}" width="254" height="54" rx="10" fill="#F2ECE2" stroke="#E2D9CB" stroke-width="1"/>\n'
            f'  <text x="{x + 14}" y="{y + 20}" fill="#77685A" font-family="\'SFMono-Regular\', Consolas, monospace" font-size="10.5" font-weight="700" letter-spacing="1">{html.escape(label)}</text>\n'
            f'  <text x="{x + 240}" y="{y + 24}" text-anchor="end" fill="#191816" font-family="Georgia, \'Times New Roman\', serif" font-size="22" font-weight="700">{html.escape(value)}</text>\n'
            f'  <text x="{x + 14}" y="{y + 41}" fill="#51483F" font-family="-apple-system, BlinkMacSystemFont, \'Segoe UI\', sans-serif" font-size="11.5">{html.escape(sub)}</text>'
        )

    return "\n".join(
        [
            '<svg xmlns="http://www.w3.org/2000/svg" width="580" height="232" viewBox="0 0 580 232" role="img" aria-labelledby="stats-title">',
            f'  <title id="stats-title">{html.escape(owner)} — Live GitHub Telemetry</title>',
            '  <rect x="1" y="1" width="578" height="230" rx="16" fill="#FAF7F2" stroke="#E2D9CB" stroke-width="1.5"/>',
            '  <rect x="28" y="24" width="4" height="24" rx="2" fill="#A95436"/>',
            '  <text x="42" y="39" fill="#191816" font-family="-apple-system, BlinkMacSystemFont, \'Segoe UI\', sans-serif" font-size="16" font-weight="700">GitHub Overview</text>',
            '  <circle cx="478" cy="34" r="4" fill="#4D7C5D"/>',
            '  <text x="488" y="38" fill="#51483F" font-family="\'SFMono-Regular\', Consolas, monospace" font-size="11" font-weight="600">LIVE SYNC</text>',
            *tiles,
            f'  <text x="28" y="213" fill="#77685A" font-family="\'SFMono-Regular\', Consolas, monospace" font-size="10.5">Synced {html.escape(stamp)} · Auto-updated by GitHub Actions</text>',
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
    for idx, (name, count) in enumerate(display_items):
        color = LANGUAGE_PALETTE[idx % len(LANGUAGE_PALETTE)]
        seg_w = (count / total) * bar_w
        if idx == len(display_items) - 1:
            seg_w = max(0.0, (bar_x + bar_w) - cursor_x)
        bar_segments.append(
            f'    <rect x="{cursor_x:.2f}" y="72" width="{seg_w:.2f}" height="14" fill="{color}"/>'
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
            f'  <text x="{lx + 20}" y="{ly}" fill="#191816" font-family="-apple-system, BlinkMacSystemFont, \'Segoe UI\', sans-serif" font-size="13" font-weight="600">{html.escape(name)}</text>\n'
            f'  <text x="{lx + 248}" y="{ly}" text-anchor="end" fill="#77685A" font-family="\'SFMono-Regular\', Consolas, monospace" font-size="12">{count} ({pct:.1f}%)</text>'
        )

    return "\n".join(
        [
            '<svg xmlns="http://www.w3.org/2000/svg" width="580" height="232" viewBox="0 0 580 232" role="img" aria-labelledby="lang-title">',
            f'  <title id="lang-title">{html.escape(owner)} — Language Distribution</title>',
            '  <defs>',
            '    <clipPath id="bar-clip">',
            '      <rect x="28" y="72" width="524" height="14" rx="7"/>',
            '    </clipPath>',
            '  </defs>',
            '  <rect x="1" y="1" width="578" height="230" rx="16" fill="#FAF7F2" stroke="#E2D9CB" stroke-width="1.5"/>',
            '  <rect x="28" y="24" width="4" height="24" rx="2" fill="#A95436"/>',
            '  <text x="42" y="39" fill="#191816" font-family="-apple-system, BlinkMacSystemFont, \'Segoe UI\', sans-serif" font-size="16" font-weight="700">Language Footprint</text>',
            f'  <text x="552" y="38" text-anchor="end" fill="#77685A" font-family="\'SFMono-Regular\', Consolas, monospace" font-size="11">{total} typed repos</text>',
            '  <rect x="28" y="72" width="524" height="14" rx="7" fill="#EFE7DA"/>',
            '  <g clip-path="url(#bar-clip)">',
            *bar_segments,
            "  </g>",
            *legend_nodes,
            f'  <text x="28" y="213" fill="#77685A" font-family="\'SFMono-Regular\', Consolas, monospace" font-size="10.5">Synced {html.escape(stamp)} · Across owned repositories</text>',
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
    """Fetch GitHub repositories/profile and update README plus SVG stat cards."""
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
        update_readme(readme_path, render_dashboard(repositories, owner))

        summary = summarize_repositories(repositories, profile)
        (assets_dir / "stats-card.svg").write_text(
            render_stats_svg(summary, owner), encoding="utf-8"
        )
        (assets_dir / "languages-card.svg").write_text(
            render_languages_svg(summary, owner), encoding="utf-8"
        )
    except (OSError, RuntimeError) as error:
        print(f"Dashboard update failed: {error}", file=sys.stderr)
        return 1

    print(
        f"Updated README and SVG stat cards with {len(repositories)} owned repositories."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
