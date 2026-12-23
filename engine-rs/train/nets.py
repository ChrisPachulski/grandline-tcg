"""The networks of engine-rs/src/net.rs in torch, and the reader of the records `grandline-engine gen` and `drill` write.

Imported by fit.py and drill.py. The sizes here are the sizes there.
"""

import os

import numpy as np
import torch
from torch import nn

N_DYN, N_SLOT, N_KIND, N_ACT, N_SCALAR = 8, 7, 20, 18, 64
SIZES = (24, 32, 256, 64, 64, 64)  # card numbers, card in a slot, two trunk layers, action layer, card reader
MARK = 7777.0
N_STATIC = 24 + 5 * 34
CARD_B, ACT_B, HEAD = 3 + 2 * N_DYN, 5 + 2 * N_ACT, 14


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
    return {"game": game, "viewer": head[:, 4].astype(np.int64), "chosen": head[:, 8].astype(np.int64), "nc": nc, "na": na, "z": zq[:, 0], "q": zq[:, 1],
            "sc": scalars, "slot": cards[:, 0], "num": cards[:, 1:3].copy().view(np.int16)[:, 0],
            "dy": cards[:, 3:].copy().view(np.int16), "kind": acts[:, 0], "refs": acts[:, 1:5].copy(),
            "f": acts[:, 5:].copy().view(np.int16)}


def join(parts):
    """The records of several files as one."""
    out = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
    out["c0"], out["a0"] = np.cumsum(out["nc"]) - out["nc"], np.cumsum(out["na"]) - out["na"]
    return out


def batch(D, ids):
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


def make(statics, sizes=SIZES):
    """The layers, with every card's fixed description kept beside them."""
    EMB, INST, T1, T2, HID, CARD_HID = sizes
    net = nn.ModuleDict({
        "c1": nn.Linear(N_STATIC, CARD_HID), "c2": nn.Linear(CARD_HID, EMB),
        "slots": nn.ModuleList([nn.Linear(EMB + N_DYN, INST) for _ in range(N_SLOT)]),
        "t1": nn.Linear(N_SLOT * INST + N_SCALAR, T1), "t2": nn.Linear(T1, T2), "value": nn.Linear(T2, 1),
        "act": nn.Linear(N_KIND + N_ACT + 2 * (EMB + N_DYN), HID), "ctx": nn.Linear(T2, HID), "pick": nn.Linear(HID, 1)})
    net.register_buffer("cards", torch.from_numpy(np.fromfile(statics, dtype=np.float32).reshape(-1, N_STATIC).copy()), persistent=False)
    net.sizes = tuple(sizes)
    return net


def forward(net, b, drop=None):
    """(value log-odds, action scores)"""
    drop, (EMB, INST) = drop or (lambda x: x), net.sizes[:2]
    emb = net["c2"](torch.relu(net["c1"](net.cards)))
    emb = torch.cat([emb[:-1], torch.zeros(1, EMB)])
    inst = torch.cat([emb[b["num"]], b["dy"]], 1)
    n = len(b["sc"])
    pools = []
    for s in range(N_SLOT):
        at = b["slot"] == s
        pools.append(torch.zeros(n, INST).index_add(0, b["crow"][at], torch.relu(net["slots"][s](inst[at]))))
    x = drop(torch.relu(net["t1"](torch.cat([*pools, b["sc"]], 1))))
    x = drop(torch.relu(net["t2"](x)))
    value = net["value"](x)[:, 0]
    if not len(b["kind"]):
        return value, None
    wide = torch.cat([inst, torch.zeros(1, inst.shape[1])])  # index -1: nothing there
    refs = b["refs"]
    tgt = wide[refs[:, 1:]].sum(1) / (refs[:, 1:] >= 0).sum(1, keepdim=True).clamp(min=1)
    a = torch.cat([nn.functional.one_hot(b["kind"], N_KIND).float(), b["f"], wide[refs[:, 0]], tgt], 1)
    return value, net["pick"](torch.relu(net["act"](a) + net["ctx"](x)[b["arow"]]))[:, 0]


def log_chances(score, b):
    """Each action's log chance within its own decision."""
    n = len(b["na"])
    top = torch.full((n,), -1e9).scatter_reduce(0, b["arow"], score.detach(), "amax")
    total = torch.zeros(n).index_add(0, b["arow"], torch.exp(score - top[b["arow"]]))
    return score - top[b["arow"]] - torch.log(total)[b["arow"]]


def save(net, path):
    """The flat file Net::load reads (each layer's weights by input, then its offsets) and a torch copy beside it."""
    out = [] if net.sizes == SIZES else [np.array([MARK, *net.sizes], dtype=np.float32)]
    for m in [net["c1"], net["c2"], *net["slots"], net["t1"], net["t2"], net["value"], net["act"], net["ctx"], net["pick"]]:
        out += [m.weight.detach().numpy().T.reshape(-1), m.bias.detach().numpy()]
    np.concatenate(out).astype(np.float32).tofile(path + ".new")
    os.replace(path + ".new", path)
    torch.save(net.state_dict(), path + ".pt")
