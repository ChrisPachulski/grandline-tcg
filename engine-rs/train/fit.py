"""Fit the value and policy networks of engine-rs/src/net.rs on records written by `grandline-engine gen`.

Usage: fit.py OUT.bin STATICS.bin DATA... [epochs=6] [batch=2048] [lr=0.002] [from=OLD.pt] [q=0.0] [pw=1.0]
              [threads=1] [sizes=24,32,256,64,64,64]

STATICS.bin comes from `grandline-engine statics`. q mixes the search's own value into the result as the value target
where a record holds one. One game in twenty is held back; the printed losses are on those games. Needs torch and
numpy, which nothing at play time does. Writes OUT.bin (flat float32, the order Net::load reads) and OUT.bin.pt.
"""

import sys
import time

import numpy as np
import torch
from nets import SIZES, batch, forward, join, load, log_chances, make, save
from torch import nn

OPT = dict(a.split("=", 1) for a in sys.argv[1:] if "=" in a)
OUT, STATICS, *FILES = [a for a in sys.argv[1:] if "=" not in a]
torch.set_num_threads(int(OPT.get("threads", 1)))
torch.manual_seed(int(OPT.get("seed", 1)))


D = join([load(f) for f in FILES])
HELD = D["game"] % 20 == 0
print(f"{len(HELD)} records of {len(np.unique(D['game']))} games, {HELD.sum()} held back, {len(D['kind'])} actions", flush=True)
NET, DROP = make(STATICS, tuple(int(x) for x in OPT["sizes"].split(",")) if "sizes" in OPT else SIZES), nn.Dropout(float(OPT.get("drop", 0.05)))


def losses(b, q):
    """(value loss, policy loss, policy hits, policy records)"""
    value, score = forward(NET, b, DROP)
    target = torch.where(b["q"] >= 0, (1 - q) * b["z"] + q * b["q"], b["z"])
    vloss = nn.functional.binary_cross_entropy_with_logits(value, target)
    use = (b["chosen"] < b["na"]) & (b["na"] > 1)
    if score is None or not use.any():
        return vloss, torch.tensor(0.0), 0, 0
    pick = (b["a0"] + b["chosen"])[use]
    top = torch.full((len(b["na"]),), -1e9).scatter_reduce(0, b["arow"], score.detach(), "amax")
    return vloss, -log_chances(score, b)[pick].mean(), int((score[pick] >= top[use]).sum()), int(use.sum())


def held():
    """Losses on the held-back games."""
    NET.eval()
    DROP.eval()
    ids = np.flatnonzero(HELD)
    v = p = hits = m = 0.0
    with torch.no_grad():
        for i in range(0, len(ids), 8192):
            b = batch(D, ids[i:i + 8192])
            a = losses(b, 0.0)
            v, p, hits, m = v + float(a[0]) * len(b["z"]), p + float(a[1]) * a[3], hits + a[2], m + a[3]
    NET.train()
    DROP.train()
    return v / len(ids), p / max(m, 1), hits / max(m, 1)


if "from" in OPT:
    NET.load_state_dict(torch.load(OPT["from"]))
    print("start: value {:.4f} policy {:.4f} top-1 {:.3f}".format(*held()), flush=True)
EPOCHS, SIZE, Q, PW = int(OPT.get("epochs", 6)), int(OPT.get("batch", 2048)), float(OPT.get("q", 0)), float(OPT.get("pw", 1))
TRAIN = np.flatnonzero(~HELD)
STEPS = EPOCHS * (len(TRAIN) // SIZE)
optim = torch.optim.AdamW(NET.parameters(), lr=float(OPT.get("lr", 0.002)), weight_decay=float(OPT.get("wd", 0.01)))
sched = torch.optim.lr_scheduler.OneCycleLR(optim, float(OPT.get("lr", 0.002)), total_steps=STEPS + 1, pct_start=0.1)
T0, RNG = time.time(), np.random.default_rng(int(OPT.get("seed", 1)))
for epoch in range(EPOCHS):
    order = RNG.permutation(TRAIN)
    for i in range(0, len(order) - SIZE + 1, SIZE):
        vl, pl, _, _ = losses(batch(D, np.sort(order[i:i + SIZE])), Q)
        optim.zero_grad()
        (vl + PW * pl).backward()
        nn.utils.clip_grad_norm_(NET.parameters(), 1.0)
        optim.step()
        sched.step()
    print("epoch {}: value {:.4f} policy {:.4f} top-1 {:.3f}  {:.0f}s".format(epoch + 1, *held(), time.time() - T0), flush=True)
    save(NET, OUT)
