"""Average several stages of one training run into one network: average.py OUT.bin STATICS.bin STAGE.pt STAGE.pt ...

The stages of a run circle around a good point; their mean is usually steadier than any one of them.
"""

import sys

import torch
from nets import make, save

OUT, STATICS, *STAGES = sys.argv[1:]
KEPT = [torch.load(p) for p in STAGES]
NET = make(STATICS)
NET.load_state_dict({k: sum(s[k] for s in KEPT) / len(KEPT) for k in KEPT[0]})
save(NET, OUT)
print(f"{OUT}: the mean of {len(KEPT)} stages")
