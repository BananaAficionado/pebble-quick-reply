"""Reads examples.txt, practice.txt and final.txt.

Each case is messages, then optionally "= what Me knows" and "~ kind", then "> reply" three times. A case
is a block of lines, or one line with " // " between messages, " => " before the replies and " | " between.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "server"))
from quickreply.model import Message  # noqa: E402


def read(name):
    text = Path(__file__).with_name(name).read_text()
    if " => " in text or " // " in text:
        text = "\n\n".join(line.replace(" => ", "\n> ").replace(" | ", "\n> ").replace(" // ", "\n")
                           for line in text.splitlines() if line and not line.startswith("#"))
    for block in text.split("\n\n"):
        rows = [r for r in block.strip().splitlines() if r and not r.startswith("#")]
        if not rows:
            continue
        said, case = [], {"replies": [], "facts": "", "kind": ""}
        for row in rows:
            if row[0] in ">=~":
                rest = row[1:].strip()
                if row[0] == ">":
                    case["replies"].append(rest)
                else:
                    case["facts" if row[0] == "=" else "kind"] = rest
            else:
                who, _, text = row.partition(": ")
                said.append((who, text))
        people = {w for w, _ in said if w != "Me"}
        case["messages"] = [Message(str(i), t, 0, me=w == "Me", who="" if w == "Me" else w) for i, (w, t) in enumerate(said)]
        case["name"] = "Group" if len(people) > 1 else next(iter(people))
        case["label"] = "\n".join("%s: %s" % s for s in said) + ("\n(knows: %s)" % case["facts"] if case["facts"] else "")
        yield case
