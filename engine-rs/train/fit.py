"""Fit the value and policy networks of engine-rs/src/net.rs on records written by `grandline-engine gen`.

Usage: fit.py OUT.bin STATICS.bin DATA... [epochs=6] [batch=2048] [lr=0.002] [from=OLD.pt] [q=0.0] [pw=1.0]
              [threads=2] [soft=0]

STATICS.bin comes from `grandline-engine statics`. q mixes the search's own value into the result as the value target
where a record holds one. One game in twenty is held back; the printed losses are on those games. Needs torch and
numpy, which nothing at play time does. Writes OUT.bin (flat float32, the order Net::load reads) and OUT.bin.pt.
"""

import sys
import time

import numpy as np
import torch
from torch import nn

N_DYN, N_SLOT, N_KIND, N_ACT, N_SCALAR = 8, 7, 20, 18, 64
EMB, INST, T1, T2, HID, CARD_HID = 16, 24, 128, 64, 64, 48
CARD_B, ACT_B, HEAD = 3 + 2 * N_DYN, 5 + 2 * N_ACT, 14
OPT = dict(a.split("=", 1) for a in sys.argv[1:] if "=" in a)
OUT, STATICS, *FILES = [a for a in sys.argv[1:] if "=" not in a]
torch.set_num_threads(int(OPT.get("threads", 2)))
torch.manual_seed(int(OPT.get("seed", 1)))


def ragged(starts, counts):
    """Flat indices of the runs starts[i] .. starts[i] + counts[i]."""
    ends = np.cumsum(counts)
    return np.repeat(starts - (ends - counts), counts) + np.arange(ends[-1] if len(ends) else 0)


def load(path, take=1.0):
    """The records of one file as arrays."""
    buf = np.fromfile(path, dtype=np.uint8)
    view, at, offs, end = memoryview(buf), 0, [], len(buf)
    fixed = HEAD + 2 * N_SCALAR
    while at + fixed <= end:
        size = fixed + view[at + 6] * CARD_B + view[at + 7] * ACT_B
        if at + size > end:
            break
        offs.append(at)
        at += size
    offs = np.array(offs, dtype=np.int64)
    if take < 1.0:
        offs = offs[np.random.default_rng(0).random(len(offs)) < take]

    def rows(starts, width):
        out = np.empty((len(starts), width), dtype=np.uint8)
        for i in range(0, len(starts), 200000):
            out[i:i + 200000] = buf[starts[i:i + 200000, None] + np.arange(width)]
        return out

    head = rows(offs, HEAD)
    game = head[:, :4].copy().view(np.uint32)[:, 0]
    nc, na = head[:, 6].astype(np.int64), head[:, 7].astype(np.int64)
    zq = head[:, 10:14].copy().view(np.int16)
    scalars = rows(offs + HEAD, 2 * N_SCALAR).view(np.int16)
    cs = offs + fixed
    cards = rows(np.repeat(cs, nc) + CARD_B * (np.arange(nc.sum()) - np.repeat(np.cumsum(nc) - nc, nc)), CARD_B)
    a0 = cs + nc * CARD_B
    acts = rows(np.repeat(a0, na) + ACT_B * (np.arange(na.sum()) - np.repeat(np.cumsum(na) - na, na)), ACT_B)
    return {"game": game, "chosen": head[:, 8].astype(np.int64), "nc": nc, "na": na, "z": zq[:, 0], "q": zq[:, 1],
            "sc": scalars, "slot": cards[:, 0], "num": cards[:, 1:3].copy().view(np.int16)[:, 0],
            "dy": cards[:, 3:].copy().view(np.int16), "kind": acts[:, 0], "refs": acts[:, 1:5].copy(),
            "f": acts[:, 5:].copy().view(np.int16)}


PARTS = [load(f) for f in FILES]
D = {k: np.concatenate([p[k] for p in PARTS]) for k in PARTS[0]}
del PARTS
D["c0"], D["a0"] = np.cumsum(D["nc"]) - D["nc"], np.cumsum(D["na"]) - D["na"]
HELD = D["game"] % 20 == 0
print(f"{len(HELD)} records of {len(np.unique(D['game']))} games, {HELD.sum()} held back, {len(D['kind'])} actions", flush=True)
S = torch.from_numpy(np.fromfile(STATICS, dtype=np.float32).reshape(-1, (24 + 5 * 34)).copy())
DON = len(S) - 1


def batch(ids):
    """Tensors of the records ids."""
    nc, na = D["nc"][ids], D["na"][ids]
    ci, ai = ragged(D["c0"][ids], nc), ragged(D["a0"][ids], na)
    crow, arow = np.repeat(np.arange(len(ids)), nc), np.repeat(np.arange(len(ids)), na)
    cbase = np.repeat(np.cumsum(nc) - nc, na)
    refs = D["refs"][ai].astype(np.int64)
    refs = np.where(refs == 255, -1, refs + cbase[:, None])
    t = torch.from_numpy
    return {"sc": t(D["sc"][ids]).float() / 1000, "slot": t(D["slot"][ci].astype(np.int64)), "num": t(D["num"][ci].astype(np.int64)),
            "dy": t(D["dy"][ci]).float() / 1000, "crow": t(crow), "arow": t(arow), "kind": t(D["kind"][ai].astype(np.int64)),
            "f": t(D["f"][ai]).float() / 1000, "refs": t(refs), "z": t(D["z"][ids]).float() / 1000, "q": t(D["q"][ids]).float() / 1000,
            "chosen": t(D["chosen"][ids]), "a0": t(np.cumsum(na) - na), "na": t(na)}


L = nn.ModuleDict({
    "c1": nn.Linear(S.shape[1], CARD_HID), "c2": nn.Linear(CARD_HID, EMB),
    "slots": nn.ModuleList([nn.Linear(EMB + N_DYN, INST) for _ in range(N_SLOT)]),
    "t1": nn.Linear(N_SLOT * INST + N_SCALAR, T1), "t2": nn.Linear(T1, T2), "value": nn.Linear(T2, 1),
    "act": nn.Linear(N_KIND + N_ACT + 2 * (EMB + N_DYN), HID), "ctx": nn.Linear(T2, HID), "pick": nn.Linear(HID, 1)})
DROP = nn.Dropout(float(OPT.get("drop", 0.05)))


def forward(b):
    """(value log-odds, action scores)"""
    emb = L["c2"](torch.relu(L["c1"](S)))
    emb = torch.cat([emb[:DON], torch.zeros(1, EMB)])
    inst = torch.cat([emb[b["num"]], b["dy"]], 1)
    n = len(b["sc"])
    pools = []
    for s in range(N_SLOT):
        at = b["slot"] == s
        pools.append(torch.zeros(n, INST).index_add(0, b["crow"][at], torch.relu(L["slots"][s](inst[at]))))
    x = DROP(torch.relu(L["t1"](torch.cat([*pools, b["sc"]], 1))))
    x = DROP(torch.relu(L["t2"](x)))
    value = L["value"](x)[:, 0]
    if not len(b["kind"]):
        return value, None
    wide = torch.cat([inst, torch.zeros(1, inst.shape[1])])  # index -1: nothing there
    refs = b["refs"]
    tgt = wide[refs[:, 1:]].sum(1) / (refs[:, 1:] >= 0).sum(1, keepdim=True).clamp(min=1)
    a = torch.cat([nn.functional.one_hot(b["kind"], N_KIND).float(), b["f"], wide[refs[:, 0]], tgt], 1)
    return value, L["pick"](torch.relu(L["act"](a) + L["ctx"](x)[b["arow"]]))[:, 0]


def losses(b, q):
    """(value loss, policy loss, policy hits, policy records)"""
    value, score = forward(b)
    target = torch.where(b["q"] >= 0, (1 - q) * b["z"] + q * b["q"], b["z"])
    vloss = nn.functional.binary_cross_entropy_with_logits(value, target)
    use = (b["chosen"] < b["na"]) & (b["na"] > 1)
    if score is None or not use.any():
        return vloss, torch.tensor(0.0), 0, 0
    n = len(b["na"])
    top = torch.full((n,), -1e9).scatter_reduce(0, b["arow"], score.detach(), "amax")
    total = torch.zeros(n).index_add(0, b["arow"], torch.exp(score - top[b["arow"]]))
    pick = (b["a0"] + b["chosen"])[use]
    logp = score[pick] - top[use] - torch.log(total[use])
    return vloss, -logp.mean(), int((score[pick] >= top[use]).sum()), int(use.sum())


def held():
    """Losses on the held-back games."""
    L.eval()
    DROP.eval()
    ids = np.flatnonzero(HELD)
    v = p = hits = m = 0.0
    with torch.no_grad():
        for i in range(0, len(ids), 8192):
            b = batch(ids[i:i + 8192])
            a = losses(b, 0.0)
            v, p, hits, m = v + float(a[0]) * len(b["z"]), p + float(a[1]) * a[3], hits + a[2], m + a[3]
    L.train()
    DROP.train()
    return v / len(ids), p / max(m, 1), hits / max(m, 1)


def save():
    """The flat file Net::load reads: each layer's weights by input, then its offsets."""
    out = []
    for m in [L["c1"], L["c2"], *L["slots"], L["t1"], L["t2"], L["value"], L["act"], L["ctx"], L["pick"]]:
        out += [m.weight.detach().numpy().T.reshape(-1), m.bias.detach().numpy()]
    np.concatenate(out).astype(np.float32).tofile(OUT)
    torch.save(L.state_dict(), OUT + ".pt")


if "from" in OPT:
    L.load_state_dict(torch.load(OPT["from"]))
    print("start: value {:.4f} policy {:.4f} top-1 {:.3f}".format(*held()), flush=True)
EPOCHS, SIZE, Q, PW = int(OPT.get("epochs", 6)), int(OPT.get("batch", 2048)), float(OPT.get("q", 0)), float(OPT.get("pw", 1))
TRAIN = np.flatnonzero(~HELD)
STEPS = EPOCHS * (len(TRAIN) // SIZE)
optim = torch.optim.AdamW(L.parameters(), lr=float(OPT.get("lr", 0.002)), weight_decay=float(OPT.get("wd", 0.01)))
sched = torch.optim.lr_scheduler.OneCycleLR(optim, float(OPT.get("lr", 0.002)), total_steps=STEPS + 1, pct_start=0.1)
T0, RNG = time.time(), np.random.default_rng(int(OPT.get("seed", 1)))
for epoch in range(EPOCHS):
    order = RNG.permutation(TRAIN)
    for i in range(0, len(order) - SIZE + 1, SIZE):
        vl, pl, _, _ = losses(batch(np.sort(order[i:i + SIZE])), Q)
        optim.zero_grad()
        (vl + PW * pl).backward()
        nn.utils.clip_grad_norm_(L.parameters(), 1.0)
        optim.step()
        sched.step()
    print("epoch {}: value {:.4f} policy {:.4f} top-1 {:.3f}  {:.0f}s".format(epoch + 1, *held(), time.time() - T0), flush=True)
    save()
