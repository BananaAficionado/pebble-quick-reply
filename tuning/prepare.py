"""Turns examples.txt into training files: python prepare.py FOLDER"""

import json
import random
import sys
from pathlib import Path

import prompts
from quickreply.suggest import Waiting, short_prompt

rows = []
for case in prompts.read("examples.txt"):
    prompt = short_prompt(Waiting(case["messages"]), case["name"], case["facts"])
    rows.append({"messages": [{"role": "user", "content": prompt}, {"role": "assistant", "content": "\n".join(case["replies"])}]})
random.Random(1).shuffle(rows)
folder = Path(sys.argv[1])
folder.mkdir(parents=True, exist_ok=True)
for name, some in (("valid", rows[:32]), ("train", rows[32:])):
    (folder / (name + ".jsonl")).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in some))
print(len(rows), "examples")
