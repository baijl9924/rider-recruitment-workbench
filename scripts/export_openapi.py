"""Export FastAPI OpenAPI 3.1 specification to docs/openapi.json."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.main import create_app


def main() -> None:
    app = create_app()
    spec = app.openapi()
    out_path = ROOT / "docs" / "openapi.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Exported OpenAPI {spec.get('openapi')} with {len(spec.get('paths', {}))} paths -> {out_path}")


if __name__ == "__main__":
    main()
