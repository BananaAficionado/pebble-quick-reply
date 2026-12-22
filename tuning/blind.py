"""Shuffles two models' answers so they can be judged without knowing whose is whose.

python blind.py old.json new.json key.json > sheet.txt    then, once judged:
python blind.py --score key.json verdicts.txt             ("12 A", "13 B" or "14 =", one to a line)
"""

import collections
import json
import random
import sys

if sys.argv[1] == "--score":
    key, count, lost = json.load(open(sys.argv[2])), collections.Counter(), []
    for line in open(sys.argv[3]):
        n, verdict = line.split()[:2]
        winner = "tie" if verdict == "=" else key[n]["AB".index(verdict)]
        count[winner] += 1
        if winner == "old":
            lost.append(int(n))
    print(dict(count), "old better on", lost)
else:
    old, new = (json.load(open(f)) for f in sys.argv[1:3])
    key = {}
    for n, (o, w) in enumerate(zip(old, new), 1):
        assert o["asked"] == w["asked"]
        pair = [("old", o), ("new", w)]
        random.SystemRandom().shuffle(pair)
        key[n] = [name for name, _ in pair]
        print("%d. %s" % (n, o["asked"].replace("\n", " // ")))
        for letter, (_, x) in zip("AB", pair):
            print("   %s: %s" % (letter, " | ".join(x["replies"]) or "(nothing)"))
    json.dump(key, open(sys.argv[3], "w"))
