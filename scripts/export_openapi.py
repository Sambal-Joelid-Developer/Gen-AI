"""Ekspor snapshot OpenAPI tanpa startup server atau panggilan Gemini."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.main import app


if __name__ == "__main__":
    target = ROOT / "docs" / "openapi.json"
    target.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Exported docs/openapi.json")
