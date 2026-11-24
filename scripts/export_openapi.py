"""Write the API's OpenAPI schema to web/openapi.json, which the site's TypeScript types are made from.

Usage (from the project root):
    uv run python -m scripts.export_openapi

`npm run api:update` in web/ runs this, then regenerates the types from the file.
CI fails if either file is out of date with the API.
"""

from __future__ import annotations

import json
from pathlib import Path

from api.main import app

OUTPUT = Path("web/openapi.json")


def main() -> None:
    OUTPUT.write_text(json.dumps(app.openapi(), indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT}")


if __name__ == "__main__":
    main()
