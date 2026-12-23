"""Make the policy network stronger by letting it play itself: proximal policy optimisation on `grandline-engine drill`.

Usage: drill.py ENGINE STATICS.bin START.pt OUTDIR [rounds=40] [games=6000] [lr=0.0003] [epochs=2] [batch=4096] [clip=0.2]
                [bonus=0.01] [lam=0.95] [self=0.7] [old=0] [made=0.5] [decks=train] [seed0=20000000] [threads=1] [every=5]

Each round plays `games` games (answers drawn from the policy's own chances, some against earlier
selves, a share `old` against today's full search), works out
how much better each answer turned out than the value network expected, and moves the policy that way in small steps.
The next round's games are played while this round's are learned from, so they lag one step. OUTDIR/pNNN.bin is kept
every `every` rounds; OUTDIR/log.txt has one line a round. A rerun goes on from OUTDIR/state.pt.
"""

import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import torch
from nets import batch, forward, join, load, log_chances, make, save
from torch import nn

OPT = dict(a.split("=", 1) for a in sys.argv[1:] if "=" in a)
ENGINE, STATICS, START, OUT = [a for a in sys.argv[1:] if "=" not in a]
DIR = Path(OUT)
DIR.mkdir(parents=True, exist_ok=True)
torch.set_num_threads(int(OPT.get("threads", 1)))
ROUNDS, GAMES, EPOCHS, SIZE = (int(OPT.get(k, d)) for k, d in (("rounds", 40), ("games", 6000), ("epochs", 2), ("batch", 4096)))
LR, CLIP, BONUS, LAM = (float(OPT.get(k, d)) for k, d in (("lr", 0.0003), ("clip", 0.2), ("bonus", 0.01), ("lam", 0.95)))
SEED0, EVERY, SELF = int(OPT.get("seed0", 20000000)), int(OPT.get("every", 5)), OPT.get("self", "0.7")
NET = make(STATICS)
optim = torch.optim.Adam(NET.parameters(), lr=LR, eps=1e-5)
done, state = 0, DIR / "state.pt"
if state.exists():
    kept = torch.load(state)
    NET.load_state_dict(kept["net"])
    optim.load_state_dict(kept["optim"])
    done = kept["round"]
    for group in optim.param_groups:
        group["lr"] = LR
else:
    NET.load_state_dict(torch.load(START))
    save(NET, str(DIR / "p000.bin"))


def play(k):
    """Start round k's games with the network as it is now."""
    save(NET, str(DIR / "now.bin"))
    old = sorted(DIR.glob("p[0-9][0-9][0-9].bin"))
    pool = [str(p) for p in ([old[0]] + old[-6:] if len(old) > 6 else old)]
    seeds = f"{SEED0 + k * GAMES}-{SEED0 + (k + 1) * GAMES - 1}"
    return subprocess.Popen([ENGINE, "drill", "|".join([str(DIR / "now.bin"), *pool]), seeds, f"out={DIR}/r{k % 2}", f"self={SELF}", f"old={OPT.get('old', '0')}",
                             f"made={OPT.get('made', '0.5')}", f"decks={OPT.get('decks', 'train')}"],
                            stdout=subprocess.PIPE, text=True)


def judge(data):
    """Each record's advantage and value target: how the seat's chance moved after it, by the network's own reading."""
    n = len(data["game"])
    values = np.empty(n, dtype=np.float32)
    with torch.no_grad():
        for i in range(0, n, 16384):
            values[i:i + 16384] = torch.sigmoid(forward(NET, batch(data, np.arange(i, min(n, i + 16384))))[0]).numpy()
    key = data["game"].astype(np.int64) * 4 + data["viewer"]
    order = np.argsort(key, kind="stable")
    v, k, z = values[order], key[order], data["z"][order] / 1000.0
    last = np.append(k[1:] != k[:-1], True)
    gain, run = np.empty(n, dtype=np.float32), 0.0
    nxt = np.where(last, z, np.append(v[1:], 0.0))
    delta = nxt - v
    for i in range(n - 1, -1, -1):
        run = delta[i] + (0.0 if last[i] else LAM * run)
        gain[i] = run
    out = np.empty(n, dtype=np.float32)
    out[order] = gain
    return values, out


def learn(data):
    """A few passes over one round. Mean value loss, entropy, how far the policy moved, and the share clipped."""
    values, gain = judge(data)
    acted = (data["chosen"] < data["na"]) & (data["na"] > 1)
    mean, dev = gain[acted].mean(), gain[acted].std() + 1e-6
    sums, count = np.zeros(4), 0
    rng = np.random.default_rng(int(data["game"][0]))
    for _ in range(EPOCHS):
        order = rng.permutation(len(values))
        for i in range(0, len(order) - SIZE + 1, SIZE):
            ids = np.sort(order[i:i + SIZE])
            b = batch(data, ids)
            value, score = forward(NET, b)
            target = torch.from_numpy(np.clip(values[ids] + gain[ids], 0, 1))
            vloss = nn.functional.binary_cross_entropy_with_logits(value, target)
            use = torch.from_numpy(acted[ids])
            logs = log_chances(score, b)
            new = logs[(b["a0"] + b["chosen"])[use]]
            old = b["q"][use]
            adv = torch.from_numpy((gain[ids] - mean) / dev)[use]
            ratio = torch.exp(new - old)
            ploss = -torch.minimum(ratio * adv, ratio.clamp(1 - CLIP, 1 + CLIP) * adv).mean()
            entropy = -(logs * torch.exp(logs)).sum() / use.sum()
            optim.zero_grad()
            (ploss + 0.5 * vloss - BONUS * entropy).backward()
            nn.utils.clip_grad_norm_(NET.parameters(), 0.5)
            optim.step()
            sums += [float(vloss), float(entropy), float((old - new).mean()), float(((ratio - 1).abs() > CLIP).float().mean())]
            count += 1
    return sums / count, gain[acted].std()


game = play(done)
for k in range(done, ROUNDS):
    t0 = time.time()
    said = game.communicate()[0].strip()
    assert game.returncode == 0, said
    t1, path = time.time(), f"{DIR}/r{k % 2}.0"
    if k + 1 < ROUNDS:
        game = play(k + 1)
    data = join([load(path)])
    (vloss, entropy, moved, cut), spread = learn(data)
    line = (f"round {k + 1}: {len(data['game'])} records, value {vloss:.4f}, entropy {entropy:.3f}, moved {moved:.4f}, clipped {cut:.3f}, "
            f"gain sd {spread:.3f}, waited {t1 - t0:.0f}s, learned {time.time() - t1:.0f}s; {said}")
    print(line, flush=True)
    with (DIR / "log.txt").open("a") as f:
        f.write(line + "\n")
    torch.save({"net": NET.state_dict(), "optim": optim.state_dict(), "round": k + 1}, state)
    if (k + 1) % EVERY == 0:
        save(NET, f"{DIR}/p{k + 1:03d}.bin")
