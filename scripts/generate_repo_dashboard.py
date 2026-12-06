#!/usr/bin/env python3
"""Refresh the profile README's public/private repository directory."""

from __future__ import annotations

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


def fetch_repositories(token: str, owner: str) -> list[dict[str, Any]]:
    """Fetch all repositories owned by the authenticated user."""
    repositories: list[dict[str, Any]] = []
    page = 1

    while True:
        query = urllib.parse.urlencode(
            {
                "affiliation": "owner",
                "per_page": API_PAGE_SIZE,
                "page": page,
                "visibility": "all",
            }
        )
        request = urllib.request.Request(
            f"https://api.github.com/user/repos?{query}",
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "profile-repository-dashboard",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                page_repositories = json.load(response)
        except urllib.error.HTTPError as error:
            raise RuntimeError(
                f"GitHub API request failed with HTTP {error.code}."
            ) from error
        except urllib.error.URLError as error:
            raise RuntimeError("Could not reach the GitHub API.") from error

        if not isinstance(page_repositories, list):
            raise RuntimeError("GitHub API returned an unexpected repository list.")

        repositories.extend(
            repository
            for repository in page_repositories
            if repository.get("owner", {}).get("login", "").casefold()
            == owner.casefold()
        )
        if len(page_repositories) < API_PAGE_SIZE:
            break
        page += 1

    return repositories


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
    public = [repository for repository in repositories if not repository["private"]]
    private = [repository for repository in repositories if repository["private"]]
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
        "",
        "<details>",
        f"<summary>Private repositories ({len(private)}; names and metadata are public)</summary>",
        "",
        _render_table(private, owner),
        "",
        "</details>",
    ]
    return "\n".join(sections)


def update_readme(readme_path: Path, dashboard: str) -> None:
    readme = readme_path.read_text(encoding="utf-8")
    start = readme.find(START_MARKER)
    end = readme.find(END_MARKER)
    if start < 0 or end < 0 or end <= start:
        raise RuntimeError("README dashboard markers are missing or out of order.")
    content_start = start + len(START_MARKER)
    updated = readme[:content_start] + "\n" + dashboard + "\n" + readme[end:]
    readme_path.write_text(updated, encoding="utf-8")


def main() -> int:
    token = os.environ.get("PROFILE_REPOS_TOKEN")
    owner = os.environ.get("PROFILE_OWNER")
    if not token:
        print(
            "PROFILE_REPOS_TOKEN is required; add it as a repository Actions secret.",
            file=sys.stderr,
        )
        return 1
    if not owner:
        print("PROFILE_OWNER is required.", file=sys.stderr)
        return 1

    readme_path = Path(__file__).resolve().parents[1] / "README.md"
    try:
        repositories = fetch_repositories(token, owner)
        if not repositories:
            raise RuntimeError(f"No repositories owned by {owner!r} were returned.")
        update_readme(readme_path, render_dashboard(repositories, owner))
    except (OSError, RuntimeError) as error:
        print(f"Dashboard update failed: {error}", file=sys.stderr)
        return 1
    print(f"Updated README with {len(repositories)} owned repositories.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
