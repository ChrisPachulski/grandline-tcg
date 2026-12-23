"""Write engine2/ai_prior.json, from which engine-rs/src/strong.rs guesses the cards an opponent may hold: how often each
card appears in the format decks whose index % 5 is 1 or 2, by Leader and by Leader colour. The other decks are passed
over, so games on them measure play against decks the guess never saw. Usage: prior.py [OUT.json]
"""

import collections
import json
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[2] / "engine"
SPLIT = (1, 2)
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ENGINE / "engine2" / "ai_prior.json"
CARDS = {c["number"]: c for c in json.loads((ENGINE / "data/corpus/cards.json").read_text(encoding="utf-8"))}
DECKS = json.loads((ENGINE.parent / "browser/web/formats.json").read_text(encoding="utf-8"))["decks"]
USED = [d for i, d in enumerate(DECKS) if i % 5 in SPLIT and all(n in CARDS for n in [d["leader"], *(n for n, _ in d["cards"])])]

leaders, colors = collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
for deck in USED:
    for num, k in deck["cards"]:
        leaders[deck["leader"]][num] += k
        for color in CARDS[deck["leader"]]["colors"]:
            colors[color][num] += k
OUT.write_text(json.dumps({"decks": len(USED), "split": f"formats.json index % 5 in {list(SPLIT)}",
                           "leaders": {k: dict(sorted(v.items())) for k, v in sorted(leaders.items())},
                           "colors": {k: dict(sorted(v.items())) for k, v in sorted(colors.items())}}, indent=0), encoding="utf-8")
print(f"{OUT}: {len(USED)} decks")
