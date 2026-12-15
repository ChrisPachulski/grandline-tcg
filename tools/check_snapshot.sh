#!/usr/bin/env bash
# Verify committed bytes without rewriting the checkout's generated card files.
set -euo pipefail
cd "$(dirname "$0")/.."
root="$PWD"
rev="$(git rev-parse --verify "${1:-HEAD}^{commit}")"
dev="${GRANDLINE_VENV:-$root/.venv}"
if [[ ! -x "$dev/bin/python" || ! -d app/node_modules ]]; then
  echo 'Need an existing GRANDLINE_VENV or .venv and app/node_modules. No setup performed.' >&2
  exit 1
fi
dev="$(cd "$dev" && pwd -P)"
sandbox="$(mktemp -d "${TMPDIR:-/tmp}/grandline-snapshot.XXXXXXXX")"
trap 'rm -rf -- "$sandbox"' EXIT
echo "Verifying $rev"
git archive "$rev" | tar xf - -C "$sandbox"
ln -s "$dev" "$sandbox/.venv"
ln -s "$root/app/node_modules" "$sandbox/app/node_modules"
export CI=1 UV_OFFLINE=1 CARGO_NET_OFFLINE=true npm_config_offline=true
export GRANDLINE_VENV="$dev" PYRIGHT_PYTHON_GLOBAL_NODE=on
export PYRIGHT_PYTHON_FORCE_VERSION="$("$dev/bin/python" -c 'from importlib.metadata import version; print(version("pyright"))')"
cd "$sandbox"
./check fast
./check full
for file in engine/playable.json engine/engine2/check_cards.json; do
  git -C "$root" show "$rev:$file" | cmp - "$file"
done
echo "Verified $rev including regenerated roster files"
