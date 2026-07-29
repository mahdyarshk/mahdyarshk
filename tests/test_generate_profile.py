from __future__ import annotations

from datetime import date
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

from scripts.generate_profile import PublicStats, compute_stats, render_svg, validate_svg, write_assets


class GeneratorTests(unittest.TestCase):
    def sample(self) -> PublicStats:
        return PublicStats("mahdyarshk", 2020, 6, 1, 2, 1, 1, 3, 4,
                           (("Python", 1),), (("safe-repo", "https://github.com/mahdyarshk/safe-repo", "tools"),))

    def test_public_stats_exclude_private_and_count_forks(self) -> None:
        user = {"login":"mahdyarshk","created_at":"2020-01-11T14:55:48Z","followers":2}
        repos = [
            {"name":"source","private":False,"fork":False,"language":"Kotlin","stargazers_count":3,
             "forks_count":1,"owner":{"login":"mahdyarshk"},"pushed_at":"2026-01-01","html_url":"x","description":"d"},
            {"name":"fork","private":False,"fork":True,"language":"Java","stargazers_count":0,
             "forks_count":0,"owner":{"login":"mahdyarshk"},"pushed_at":"2025-01-01","html_url":"y","description":""},
            {"name":"private","private":True,"fork":False,"language":"Python","stargazers_count":99,
             "forks_count":99,"owner":{"login":"mahdyarshk"}},
        ]
        stats = compute_stats(user, repos, date(2026, 7, 29))
        self.assertEqual((stats.public_repositories, stats.public_source_repositories, stats.public_forks), (2, 1, 1))
        self.assertEqual((stats.stars_received, stats.forks_received), (3, 1))
        self.assertEqual(stats.primary_languages, (("Kotlin", 1),))

    def test_svg_is_deterministic_valid_and_escaped(self) -> None:
        stats = PublicStats.from_dict({**self.sample().__dict__, "username":"<script>alert(1)</script>"})
        first = render_svg(stats, "dark")
        second = render_svg(stats, "dark")
        self.assertEqual(first, second)
        validate_svg(first)
        ET.fromstring(first)
        self.assertNotIn("<script>", first)
        self.assertIn("&lt;script&gt;", first)

    def test_light_and_dark_assets_created(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.assertTrue(write_assets(self.sample(), root))
            self.assertFalse(write_assets(self.sample(), root))
            self.assertTrue((root / "profile-light.svg").is_file())
            self.assertTrue((root / "profile-dark.svg").is_file())


if __name__ == "__main__":
    unittest.main()
