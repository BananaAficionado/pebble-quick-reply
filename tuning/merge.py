"""Adds trained weights to the original model: python merge.py BASE_FOLDER ADAPTER.safetensors SCALE

Changes the model's files in place. Run it on a copy.
"""

import sys
from pathlib import Path

from safetensors import safe_open
from safetensors.torch import load_file, save_file

base, scale, used = Path(sys.argv[1]), float(sys.argv[3]), set()
adapter = load_file(sys.argv[2])
for file in sorted(base.glob("model*.safetensors")):
    with safe_open(file, "pt") as f:
        weights, about = {k: f.get_tensor(k) for k in f.keys()}, f.metadata()
    for name in weights:
        a, b = (adapter.get(name.replace(".weight", end)) for end in (".lora_a", ".lora_b"))
        if a is not None:
            weights[name] = (weights[name].float() + scale * (b.T.float() @ a.T.float())).to(weights[name].dtype).contiguous()
            used.add(name)
    save_file(weights, file, about)
assert used and len(used) * 2 == len(adapter), "%d of %d used" % (len(used) * 2, len(adapter))
print("Merged %d layers" % len(used))
