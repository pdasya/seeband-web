#!/usr/bin/env bash
# Build the offline USB bundle for x86_64 Linux (run where there is internet; needs uv).
# Usage: bash tools/neural_start/bundle/build_bundle.sh OUT_DIR [--train]
#   --train adds torch (CUDA 12.8 wheels from PyPI, ~4 GB) and zuko for train.sh.
set -euo pipefail

OUT="${1:?usage: build_bundle.sh OUT_DIR [--train]}"
TRAIN="${2:-}"
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
PY_VERSION="3.13"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

rm -rf "$OUT"
mkdir -p "$OUT/code" "$OUT/wheels"

# A relocatable CPython (python-build-standalone) through uv.
UV_PYTHON_INSTALL_DIR="$TMP/python" uv python install --no-bin "$PY_VERSION" >/dev/null
PY_DIR="$(find "$TMP/python" -maxdepth 1 -type d -name "cpython-$PY_VERSION.*-linux-x86_64-gnu" | head -1)"
tar -czf "$OUT/python.tar.gz" -C "$TMP/python" "$(basename "$PY_DIR")"

# Wheels at the versions the repository locks.
version() { awk -v n="$1" '$0 == "name = \"" n "\"" {getline; gsub(/version = |"/, ""); print; exit}' "$REPO/uv.lock"; }
"$PY_DIR/bin/python$PY_VERSION" -m pip download --quiet --only-binary=:all: \
  --platform manylinux_2_28_x86_64 --platform manylinux2014_x86_64 \
  --python-version "$PY_VERSION" --implementation cp -d "$OUT/wheels" \
  "numpy==$(version numpy)" "scipy==$(version scipy)" "mpmath==$(version mpmath)"
if [ "$TRAIN" = "--train" ]; then
  # torch pulls its own mpmath (sympy pins it below 1.4); the core does not import mpmath.
  "$PY_DIR/bin/python$PY_VERSION" -m pip download --quiet --only-binary=:all: \
    --platform manylinux_2_28_x86_64 --platform manylinux_2_27_x86_64 \
    --platform manylinux_2_17_x86_64 --platform manylinux2014_x86_64 \
    --python-version "$PY_VERSION" --implementation cp -d "$OUT/wheels" \
    torch zuko "numpy==$(version numpy)" "scipy==$(version scipy)"
fi

mkdir -p "$OUT/code/seeband_core" "$OUT/code/neural_start"
cp -r "$REPO/packages/seeband_core/src/seeband_core" "$OUT/code/seeband_core/"
cp -r "$REPO/tools/neural_start/neural_start" "$OUT/code/neural_start/"
find "$OUT/code" -name "__pycache__" -type d -prune -exec rm -rf {} +
cp "$REPO/tools/neural_start/bundle/run.sh" "$REPO/tools/neural_start/bundle/README.md" "$OUT/"
if [ "$TRAIN" = "--train" ]; then
  cp "$REPO/tools/neural_start/bundle/train.sh" "$REPO/tools/neural_start/bundle/README-train.md" "$OUT/"
fi
COMMIT="$(git -C "$REPO" rev-parse HEAD)"
if ! git -C "$REPO" diff --quiet HEAD -- packages/seeband_core/src tools/neural_start; then
  COMMIT="$COMMIT-dirty"
fi
echo "$COMMIT" > "$OUT/COMMIT"
du -sh "$OUT"
