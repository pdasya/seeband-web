#!/usr/bin/env bash
# Neural start, phase 1 pilot 2: 1.2M structures, nets on the GPU, ladder, evaluation, offline.
# Usage:  bash train.sh        (continues where a stopped run ended)
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="${NEURAL_START_HOME:-$HOME/seeband-neural-start}"
# Each pilot run writes to its own folder. The test set of the first pilot (same generator,
# seed 2) is reused; training data are 1.2M structures (the first 300k equal the old ones).
RUN="pilot2"
OUT="$WORK/$RUN"
PREVIOUS="$WORK/pilot"

echo "== SeeBand neural start, phase 1 pilot =="
echo "Bundle: $HERE"
echo "Work folder: $WORK"
mkdir -p "$WORK" "$OUT"
rm -rf "$WORK/code"
cp -r "$HERE/code" "$WORK/code"
cp "$HERE/COMMIT" "$WORK/COMMIT"

if [ ! -x "$WORK/python/bin/python3.13" ]; then
  echo "Installing Python 3.13 into $WORK/python ..."
  rm -rf "$WORK/python" "$WORK/venv" "$WORK/venv-train"
  mkdir -p "$WORK/python"
  tar -xzf "$HERE/python.tar.gz" -C "$WORK/python" --strip-components=1
fi
if [ ! -x "$WORK/venv-train/bin/python" ]; then
  "$WORK/python/bin/python3.13" -m venv "$WORK/venv-train"
fi
PY="$WORK/venv-train/bin/python"
if ! "$PY" -c "import torch, zuko, numpy, scipy" 2>/dev/null; then
  # The wheels come either whole in wheels/ or as parts of one tar in train-parts/ (files on the
  # stick written in 24 MB pieces); the parts are joined on the home disk.
  LINKS=(--find-links "$HERE/wheels")
  if ls "$HERE"/train-parts/wheels-train.tar.part-* >/dev/null 2>&1; then
    echo "Joining the wheel parts into $WORK/wheels-train ..."
    rm -rf "$WORK/wheels-train"
    cat "$HERE"/train-parts/wheels-train.tar.part-* | tar -x -C "$WORK"
    LINKS+=(--find-links "$WORK/wheels-train")
  fi
  echo "Installing torch, zuko, numpy, scipy (offline, ~4 GB, a few minutes) ..."
  "$PY" -m pip install --no-index "${LINKS[@]}" --quiet torch zuko numpy scipy
fi

export PYTHONPATH="$WORK/code/seeband_core:$WORK/code/neural_start"
export NEURAL_START_COMMIT="$(cat "$WORK/COMMIT")"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
mkdir -p "$OUT"
for item in data_test examples_test_a.npz examples_test_b.npz; do
  if [ -e "$PREVIOUS/$item" ] && [ ! -e "$OUT/$item" ]; then
    ln -s "$PREVIOUS/$item" "$OUT/$item"
    echo "Reusing $item from $PREVIOUS"
  fi
done
LOG="$OUT/log_$(date +%Y%m%d_%H%M%S).txt"

{
  echo "== GPU =="
  nvidia-smi || echo "nvidia-smi not found: training runs on the CPU"
  "$PY" -c "import torch; print('torch', torch.__version__, 'CUDA:', torch.cuda.is_available())"
  echo "== Self-checks =="
} 2>&1 | tee "$LOG"
set +e
"$PY" -m neural_start check --out "$OUT/checks" 2>&1 | tee -a "$LOG"
CHECK=${PIPESTATUS[0]}
if [ "$CHECK" -eq 0 ]; then
  "$PY" -m neural_start pilot --out "$OUT" --train-count 1200000 \
    --sizes 10000,30000,100000,300000,1200000 --budgets 3,5,8,15 --big-budget 30 \
    --variant-size 300000 2>&1 | tee -a "$LOG"
  STATUS=${PIPESTATUS[0]}
else
  STATUS=$CHECK
fi
set -e

# What to bring back: report, fit results, nets and logs; not the datasets (several GB).
STAMP="$(date +%Y%m%d_%H%M%S)"
PACK="$WORK/${RUN}_$STAMP.tar.gz"
(cd "$WORK" && tar -czf "$PACK" --exclude="$RUN/data_*" --exclude="$RUN/examples_*" "$RUN")
if cp "$PACK" "$HERE/" 2>/dev/null && sync; then
  echo
  echo "Copied to the USB stick: $(basename "$PACK")"
  echo "Eject the stick in the file manager before pulling it out."
else
  echo
  echo "Could not write to the USB stick. Copy by hand: $PACK"
fi
exit "$STATUS"
