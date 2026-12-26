#!/usr/bin/env bash
# Neural start, phase 0: self-checks, speed profile, dataset and report, offline.
# Usage:  bash run.sh            (10 000 structures)
#         bash run.sh 300000     (another count)
set -euo pipefail

COUNT="${1:-10000}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="${NEURAL_START_HOME:-$HOME/seeband-neural-start}"

echo "== SeeBand neural start, phase 0 =="
echo "Bundle: $HERE"
echo "Work folder: $WORK"
if [ "$(uname -m)" != "x86_64" ]; then
  echo "This bundle is for x86_64 Linux; this machine is $(uname -m)." >&2
  exit 1
fi

# A USB stick (FAT/exFAT) cannot hold a Python install with links, so everything runs from the
# home disk. Code is refreshed on every run; Python and packages are installed once.
mkdir -p "$WORK"
rm -rf "$WORK/code"
cp -r "$HERE/code" "$WORK/code"
cp "$HERE/COMMIT" "$WORK/COMMIT"

PY="$WORK/python/bin/python3.13"
if [ ! -x "$PY" ]; then
  echo "Installing Python 3.13 into $WORK/python ..."
  rm -rf "$WORK/python" "$WORK/venv"
  mkdir -p "$WORK/python"
  tar -xzf "$HERE/python.tar.gz" -C "$WORK/python" --strip-components=1
fi
if [ ! -x "$WORK/venv/bin/python" ]; then
  "$WORK/python/bin/python3.13" -m venv "$WORK/venv"
fi
PY="$WORK/venv/bin/python"
if ! "$PY" -c "import numpy, scipy, mpmath" 2>/dev/null; then
  echo "Installing numpy, scipy, mpmath (offline) ..."
  "$PY" -m pip install --no-index --find-links "$HERE/wheels" --quiet numpy scipy mpmath
fi

export PYTHONPATH="$WORK/code/seeband_core:$WORK/code/neural_start"
export NEURAL_START_COMMIT="$(cat "$WORK/COMMIT")"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1

STAMP="$(date +%Y%m%d_%H%M%S)"
OUT="$WORK/results/run_$STAMP"
mkdir -p "$OUT"
set +e
"$PY" -m neural_start all --out "$OUT" --count "$COUNT" 2>&1 | tee "$OUT/log.txt"
STATUS=${PIPESTATUS[0]}
set -e
# The archive is made before the log ends; add the full log next to it.
cp "$OUT/log.txt" "$WORK/results/run_${STAMP}_log.txt"

# sync: a stick pulled out right after cp keeps empty files (seen on the first run).
if cp "$WORK/results/run_$STAMP.tar.gz" "$WORK/results/run_${STAMP}_log.txt" "$HERE/" 2>/dev/null \
  && sync; then
  echo
  echo "Copied to the USB stick: run_$STAMP.tar.gz and run_${STAMP}_log.txt"
  echo "Bring these two files back. Eject the stick in the file manager before pulling it out."
else
  echo
  echo "Could not write to the USB stick. Copy these two files by hand:"
  echo "  $WORK/results/run_$STAMP.tar.gz"
  echo "  $WORK/results/run_${STAMP}_log.txt"
fi
exit "$STATUS"
