"""Answers every test with a model: python run.py OLLAMA_URL MODEL final.txt > answers.json"""

import json
import sys
import time

import prompts
from quickreply.context import Known
from quickreply.suggest import Ollama


class Knows:
    case = None

    def about(self, text, kind):
        return Known([self.case["facts"]], self.case["kind"]) if self.case["facts"] else Known([])


knows = Knows()
model = Ollama([sys.argv[1]], sys.argv[2], context=knows)
model("Sam", [prompts.Message("0", "Hello", 0)])
out = []
for case in prompts.read(sys.argv[3]):
    knows.case, began = case, time.time()
    out.append({"asked": case["label"], "replies": model(case["name"], case["messages"]), "seconds": round(time.time() - began, 2)})
json.dump(out, sys.stdout, ensure_ascii=False, indent=1)
