import tempfile
import unittest
from pathlib import Path

from scripts.generate_repo_dashboard import render_dashboard, update_readme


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
