import tempfile
import unittest
from pathlib import Path

from scripts.build_pages import build_pages


class PagesBuildTests(unittest.TestCase):
    def test_builds_relative_static_site_with_configured_api_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "site"
            build_pages(output, "https://example.onrender.com/")

            html = (output / "index.html").read_text(encoding="utf-8")
            self.assertIn('href="./static/style.css?v=5"', html)
            self.assertIn('src="./static/config.js?v=1"', html)
            self.assertIn('src="./static/app.js?v=5"', html)
            self.assertNotIn("url_for(", html)
            self.assertEqual(
                (output / "static" / "config.js").read_text(encoding="utf-8"),
                'window.GAME_API_BASE_URL = "https://example.onrender.com";\n',
            )
            self.assertTrue((output / "static" / "app.js").is_file())

    def test_rejects_non_https_api_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                build_pages(Path(tmp) / "site", "http://example.onrender.com")


if __name__ == "__main__":
    unittest.main()
