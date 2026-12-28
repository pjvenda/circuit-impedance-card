"""Writes test/installations/card.json: what the card gets for each example,
and the Zs that the integration works out, which the card must agree with."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "test/python"))

from alone import load  # noqa: E402


def examples() -> str:
    installation, card, inference = load("installation"), load("card"), load("inference")
    result = {}
    for path in sorted((ROOT / "test/installations").glob("*.yaml")):
        home = installation.read(installation.load_yaml(path.read_text(encoding="utf-8")))
        found = inference.infer(home)
        result[path.stem] = {
            "config": card.card_config(home),
            "zs": {
                item.id: {
                    "value": round(found[item.id].zs.value, 9),
                    "guess": found[item.id].zs.guess,
                    "missing": len(found[item.id].missing),
                }
                for item in home.items
                if item.kind != "grid" and found[item.id].zs
            },
        }
    return json.dumps(result, indent=1, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    (ROOT / "test/installations/card.json").write_text(examples(), encoding="utf-8")
