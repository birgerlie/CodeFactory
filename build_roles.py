"""Bundle only reviewed instructions for a pinned, private worker."""

import json
import re
from pathlib import Path

base = Path(__file__).parent


def bundle():
    ref = base / "skills/code-factory/references"
    roles = {}
    for path in sorted((ref / "roles").glob("*.md")):
        role = path.read_text()
        cards = [
            (ref / "methods" / name).read_text()
            for name in re.findall(r"\.\./methods/([a-z-]+\.md)", role)
        ]
        if not cards:
            raise ValueError(path)
        soul = (ref / "people" / path.stem / "SOUL.md").read_text()
        roles[path.stem] = role + soul + "\n" + "\n".join(cards)
    return roles


if __name__ == "__main__":
    (base / "runner/roles.json").write_text(
        json.dumps(bundle(), ensure_ascii=False, indent=2) + "\n"
    )
