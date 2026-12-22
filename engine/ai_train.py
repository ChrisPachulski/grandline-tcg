"""Training tools for engine2/ai_public.py. Standard library only.

  ai_train.py prior
      Write engine2/ai_prior.json: how often each card appears in the format decks whose index % 5 is 1 or 2, by Leader
      and by Leader colour. Decks with index % 5 == 0 are held out and never read past their position in the list;
      index % 5 in 3, 4 stay out of the prior so games on them measure play against decks the prior never saw.
  ai_train.py fit <out.json> <transcript dir>...
      Replay every recorded game (arena_levels.py record=dir), take the position at each end of turn with
      ai_public.features, label it with whether the seat ending the turn won, and fit a ridge logistic model by Newton
      steps. One game in five is kept out of the fit and scored (log loss against ai.py's evaluator alone).
"""

###############
# Imports and constants
###############

import collections
import json
import math
import os
import sys
from pathlib import Path

os.environ["GRANDLINE_SKIP_CHECKS"] = "1"
ENGINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ENGINE_DIR))

from engine2 import ai_public, core, game

FORMATS = ENGINE_DIR.parent / "browser" / "web" / "formats.json"
PRIOR_PATH = ENGINE_DIR / "engine2" / "ai_prior.json"
PRIOR_SPLIT = (1, 2)
RIDGE = 3.0                                   # L2 penalty on standardized weights (the bias is free)
NEWTON_STEPS = 12
POTENTIAL = 0.25                              # beam ranking bonus per attack still open, in log-odds


###############
# The opponent-deck prior
###############


def build_prior() -> dict:
    """Card counts by Leader and by Leader colour over the prior split of the format decks."""
    decks = json.loads(FORMATS.read_text(encoding="utf-8"))["decks"]
    leaders, colors = collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
    used = 0
    for deck in (d for i, d in enumerate(decks) if i % 5 in PRIOR_SPLIT):
        if deck["leader"] not in core.CARDS or any(n not in core.CARDS for n, _ in deck["cards"]):
            continue
        used += 1
        for num, k in deck["cards"]:
            leaders[deck["leader"]][num] += k
            for color in core.info(deck["leader"])["colors"]:
                colors[color][num] += k
    return {"decks": used, "split": f"formats.json index % 5 in {list(PRIOR_SPLIT)}",
            "leaders": {k: dict(sorted(v.items())) for k, v in sorted(leaders.items())},
            "colors": {k: dict(sorted(v.items())) for k, v in sorted(colors.items())}}


###############
# Positions from recorded games
###############


def positions(transcript: dict) -> list[tuple[list[float], int]]:
    """(features, 1 if the seat ending its turn went on to win) at every end of turn of a decided game."""
    if not transcript.get("winner"):
        return []
    d1, d2 = transcript["decks"]
    state = game.new_game(list(d1["cards"]), list(d2["cards"]), d1["leader"], d2["leader"], transcript["seed"],
                          transcript["first"])
    out = []
    for entry in transcript["actions"]:
        if entry["action"]["kind"] == "end_turn":
            out.append((ai_public.features(state), int(transcript["winner"] == entry["seat"])))
        game.apply(state, entry["seat"], entry["action"])
    return out


def load_games(dirs: list[str]) -> list[list[tuple[list[float], int]]]:
    """The positions of every decided game under the directories, one list per game, in file-name order."""
    files = sorted(f for d in dirs for f in Path(d).glob("*.json"))
    return [rows for rows in (positions(json.loads(f.read_text(encoding="utf-8"))) for f in files) if rows]


###############
# Ridge logistic regression by Newton steps
###############


def solve(a: list[list[float]], b: list[float]) -> list[float]:
    """x with a x = b, by Gaussian elimination with partial pivoting."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[piv] = m[piv], m[col]
        for r in range(col + 1, n):
            f = m[r][col] / m[col][col]
            if f:
                for c in range(col, n + 1):
                    m[r][c] -= f * m[col][c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (m[r][n] - sum(m[r][c] * x[c] for c in range(r + 1, n))) / m[r][r]
    return x


def fit(xs: list[list[float]], ys: list[int], ridge: float) -> list[float]:
    """Weights of a logistic model on raw features (column 0 is the constant 1), fitted on standardized columns."""
    n, k = len(xs), len(xs[0])
    mean = [0.0] + [sum(x[j] for x in xs) / n for j in range(1, k)]
    sd = [1.0] + [math.sqrt(sum((x[j] - mean[j]) ** 2 for x in xs) / n) or 1.0 for j in range(1, k)]
    zs = [[1.0] + [(x[j] - mean[j]) / sd[j] for j in range(1, k)] for x in xs]
    w = [0.0] * k
    for _ in range(NEWTON_STEPS):
        grad = [-(ridge * w[j] if j else 0.0) for j in range(k)]
        hess = [[(ridge if i == j and i else 0.0) for j in range(k)] for i in range(k)]
        for z, y in zip(zs, ys):
            p = 1 / (1 + math.exp(-max(-30.0, min(30.0, sum(wj * zj for wj, zj in zip(w, z))))))
            s = p * (1 - p)
            for i in range(k):
                grad[i] += (y - p) * z[i]
                si, row = s * z[i], hess[i]
                for j in range(i, k):
                    row[j] += si * z[j]
        for i in range(k):
            for j in range(i):
                hess[i][j] = hess[j][i]
        w = [wj + dj for wj, dj in zip(w, solve(hess, grad))]
    raw = [w[j] / sd[j] for j in range(k)]
    raw[0] = w[0] - sum(w[j] * mean[j] / sd[j] for j in range(1, k))
    return raw


def log_loss(w: list[float], xs: list[list[float]], ys: list[int]) -> float:
    """Mean negative log likelihood of the labels under the model."""
    total = 0.0
    for x, y in zip(xs, ys):
        z = max(-30.0, min(30.0, sum(wj * xj for wj, xj in zip(w, x))))
        total += math.log1p(math.exp(-z)) if y else math.log1p(math.exp(z))
    return total / max(1, len(xs))


def train(out: Path, dirs: list[str]) -> None:
    """Fit, score on the games kept out, refit on every game and write the value file."""
    games = load_games(dirs)
    held = [g for i, g in enumerate(games) if i % 5 == 0]
    kept = [g for i, g in enumerate(games) if i % 5 != 0]
    flat = lambda gs: ([x for g in gs for x, _ in g], [y for g in gs for _, y in g])  # noqa: E731
    (xk, yk), (xh, yh), (xa, ya) = flat(kept), flat(held), flat(games)
    edge_only = lambda xs: [x[:2] for x in xs]  # noqa: E731 - bias and ai.py's evaluator
    w_edge, w_part = fit(edge_only(xk), yk, RIDGE), fit(xk, yk, RIDGE)
    report = {"games": len(games), "positions": len(xa), "held_games": len(held), "held_positions": len(xh),
              "held_log_loss_constant": log_loss([math.log(max(1e-9, sum(yk) / max(1, len(yk) - sum(yk))))], [[1.0]] * len(xh), yh),
              "held_log_loss_evaluator_only": log_loss(w_edge, edge_only(xh), yh),
              "held_log_loss_model": log_loss(w_part, xh, yh), "ridge": RIDGE, "dirs": dirs}
    weights = fit(xa, ya, RIDGE)
    out.write_text(json.dumps({"names": ai_public.FEATURES, "weights": weights, "potential": POTENTIAL,
                               "fit": report}, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))
    print("\n".join(f"{n:22s} {w:+.4f}" for n, w in zip(ai_public.FEATURES, weights)))


###############
# Command line
###############

if len(sys.argv) > 1 and sys.argv[1] == "prior":
    PRIOR_PATH.write_text(json.dumps(build_prior(), indent=0), encoding="utf-8")
    print(f"ai_train: wrote {PRIOR_PATH}")
elif len(sys.argv) > 3 and sys.argv[1] == "fit":
    train(Path(sys.argv[2]), sys.argv[3:])
else:
    sys.exit(__doc__)
