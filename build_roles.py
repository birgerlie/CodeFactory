"""Bundle only reviewed instructions for a pinned, private worker."""

import json
import re
from functools import cache
from pathlib import Path

base = Path(__file__).parent


def _role_cards():
    ref = base / "skills/code-factory/references"
    for path in sorted((ref / "roles").glob("*.md")):
        role = path.read_text()
        cards = [
            (ref / folder / name).read_text()
            for folder, name in re.findall(r"\.\./(methods|engineering)/([a-z-]+\.md)", role)
        ]
        if not cards:
            raise ValueError(path)
        soul = (ref / "people" / path.stem / "SOUL.md").read_text()
        title = soul.partition("\n")[0]
        if not title.startswith("# ") or not title[2:].strip():
            raise ValueError(path)
        yield path.stem, title[2:], role + soul + "\n" + "\n".join(cards)


def bundle():
    return {name: card for name, _, card in _role_cards()}


@cache
def role_labels() -> dict[str, str]:
    """Use the role's SOUL heading in both the board and the job selector."""
    return {name: label for name, label, _ in _role_cards()}


if __name__ == "__main__":
    (base / "runner/roles.json").write_text(
        json.dumps(bundle(), ensure_ascii=False, indent=2) + "\n"
    )
