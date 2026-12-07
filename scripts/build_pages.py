"""Build the Flask template and assets into a GitHub Pages site."""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]


def build_pages(output_dir: Path, api_base_url: str) -> None:
    api_base_url = api_base_url.strip().rstrip("/")
    parsed_url = urlsplit(api_base_url)
    if parsed_url.scheme != "https" or not parsed_url.netloc or parsed_url.query or parsed_url.fragment:
        raise ValueError("The API base URL must be an HTTPS URL without a query or fragment.")

    html = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    replacements = {
        "{{ url_for('static', filename='style.css', v='5') }}": "./static/style.css?v=5",
        "{{ url_for('static', filename='config.js', v='1') }}": "./static/config.js?v=1",
        "{{ url_for('static', filename='app.js', v='5') }}": "./static/app.js?v=5",
    }
    for template_value, static_value in replacements.items():
        if template_value not in html:
            raise RuntimeError(f"Expected asset reference missing from index template: {template_value}")
        html = html.replace(template_value, static_value)
    if "url_for(" in html:
        raise RuntimeError("The Pages HTML still contains a Flask template reference.")

    output_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / "static", output_dir / "static", dirs_exist_ok=True)
    (output_dir / "static" / "config.js").write_text(
        f"window.GAME_API_BASE_URL = {json.dumps(api_base_url)};\n",
        encoding="utf-8",
    )
    (output_dir / "index.html").write_text(html, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("_site"))
    parser.add_argument("--api-base-url", required=True)
    args = parser.parse_args()
    try:
        build_pages(args.output_dir, args.api_base_url)
    except (OSError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
