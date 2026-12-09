"""Write the API's OpenAPI schema (source of the generated TypeScript DTOs).

python scripts/export_openapi.py frontend/openapi.json
cd frontend && npx openapi-typescript openapi.json -o src/lib/api/schema.d.ts
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sentinel.api.main import create_app  # noqa: E402


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "frontend/openapi.json")
    schema = create_app().openapi()
    out.write_text(json.dumps(schema, indent=1, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
