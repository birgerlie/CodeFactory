import json
from pathlib import Path

from jsonschema import validate

BASE = Path(__file__).resolve().parent


def catalog(query: str = "") -> list[dict]:
    """Find service recipes by need, provider or capability. Metadata only, no activation."""
    schema = json.loads((BASE / "service.schema.json").read_text())
    result = []
    for f in sorted((BASE / "services").glob("*.json")):
        item = json.loads(f.read_text())
        validate(item, schema)
        if item["id"] != f.stem:
            raise ValueError("ID må være filnavnet")
        if query.casefold() in json.dumps(item, ensure_ascii=False).casefold():
            result.append(item)
    return result
