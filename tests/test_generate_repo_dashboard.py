import tempfile
import unittest
from pathlib import Path

from scripts.generate_repo_dashboard import (
    render_activity_graph_svg,
    render_dashboard,
    render_dino_commits_svg,
    render_languages_svg,
    render_stats_svg,
    summarize_repositories,
    update_readme,
)


class RepositoryDashboardTests(unittest.TestCase):
    def test_dashboard_groups_visibility_and_escapes_descriptions(self):
        repositories = [
            {
                "name": "public-app",
                "private": False,
                "language": "TypeScript",
                "description": "A public | project",
                "html_url": "https://github.com/Haseebraza12/public-app",
            },
            {
                "name": "private-tool",
                "private": True,
                "language": "Python",
                "description": "Internal tool",
                "html_url": "https://github.com/Haseebraza12/private-tool",
            },
        ]

        dashboard = render_dashboard(repositories, "Haseebraza12")

        self.assertIn("**2 repositories**", dashboard)
        self.assertIn("Public repositories (1)", dashboard)
        self.assertIn("Private repositories (1; names and metadata are public)", dashboard)
        self.assertIn("A public &#124; project", dashboard)
        self.assertIn("[private-tool](https://github.com/Haseebraza12/private-tool)", dashboard)

    def test_summarize_and_render_offwhite_svg_cards(self):
        repositories = [
            {"name": "a", "private": False, "language": "Python", "stargazers_count": 5, "forks_count": 2},
            {"name": "b", "private": False, "language": "TypeScript", "stargazers_count": 3, "forks_count": 1},
            {"name": "c", "private": True, "language": "Python", "stargazers_count": 0, "forks_count": 0},
        ]
        summary = summarize_repositories(repositories, {"followers": 12})

        self.assertEqual(summary["total_repos"], 3)
        self.assertEqual(summary["public_repos"], 2)
        self.assertEqual(summary["private_repos"], 1)
        self.assertEqual(summary["total_stars"], 8)
        self.assertEqual(summary["total_forks"], 3)
        self.assertEqual(summary["followers"], 12)

        stats_svg = render_stats_svg(summary, "Haseebraza12", synced_at="2026-12-06 UTC")
        lang_svg = render_languages_svg(summary, "Haseebraza12", synced_at="2026-12-06 UTC")
        days = [("2026-12-01", 3), ("2026-12-02", 9), ("2026-12-03", 5), ("2026-12-04", 12)]
        pulse_svg = render_activity_graph_svg(days, "Haseebraza12")
        dino_svg = render_dino_commits_svg(days, summary, "Haseebraza12", 29)

        self.assertIn('fill="#FAF7F2"', stats_svg)
        self.assertIn("GitHub Overview</title>", stats_svg)
        self.assertIn("<path ", stats_svg)
        self.assertIn('fill="#FAF7F2"', lang_svg)
        self.assertIn("Language Distribution</title>", lang_svg)
        self.assertIn('fill="#FAF7F2"', pulse_svg)
        self.assertIn('fill="#FAF7F2"', dino_svg)
        self.assertIn("<animateTransform", dino_svg)

    def test_update_readme_replaces_only_the_marked_dashboard(self):
        with tempfile.TemporaryDirectory() as directory:
            readme = Path(directory) / "README.md"
            readme.write_text(
                "Before\n<!-- REPOSITORY_DASHBOARD:START -->\nold\n"
                "<!-- REPOSITORY_DASHBOARD:END -->\nAfter\n",
                encoding="utf-8",
            )

            update_readme(readme, "new dashboard")

            result = readme.read_text(encoding="utf-8")
            self.assertIn("Before\n", result)
            self.assertIn("new dashboard", result)
            self.assertIn("\nAfter\n", result)
            self.assertNotIn("old", result)

    def test_update_readme_rejects_missing_markers(self):
        with tempfile.TemporaryDirectory() as directory:
            readme = Path(directory) / "README.md"
            readme.write_text("No dashboard here", encoding="utf-8")

            with self.assertRaisesRegex(RuntimeError, "markers are missing"):
                update_readme(readme, "dashboard")


if __name__ == "__main__":
    unittest.main()
