#!/usr/bin/env bash
# Neural start for the other band models: KPB (Kane + parabolic) and TPB (three parabolic bands).
# Per model: 1.2M training and 3000 test structures, a flow net (up to 60 min on the GPU), and
# its recovery on the test windows. Offline, in the venv the earlier pilots installed.
# Usage:  bash train.sh        (continues where a stopped run ended)
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="${NEURAL_START_HOME:-$HOME/seeband-neural-start}"
RUN="models1"
OUT="$WORK/$RUN"

echo "== SeeBand neural start: KPB and TPB =="
echo "Bundle: $HERE"
echo "Work folder: $WORK"
mkdir -p "$WORK" "$OUT"
rm -rf "$WORK/code-models"
cp -r "$HERE/code" "$WORK/code-models"
PY="$WORK/venv-train/bin/python"
if ! "$PY" -c "import torch, zuko, numpy, scipy" 2>/dev/null; then
  echo "No training venv at $WORK/venv-train (made by the pilots). Stop and send a photo."
  exit 1
fi
# The core compiles its Fermi integrals with numba (added after the pilots): installed offline from
# the wheels in this bundle, only if missing.
if ! "$PY" -c "import numba" 2>/dev/null; then
  echo "Installing numba (offline, from wheels/) ..."
  "$PY" -m pip install --no-index --find-links "$HERE/wheels" --quiet numba
fi

export PYTHONPATH="$WORK/code-models/seeband_core:$WORK/code-models/neural_start"
export NEURAL_START_COMMIT="$(cat "$HERE/COMMIT")"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
LOG="$OUT/log_$(date +%Y%m%d_%H%M%S).txt"
{
  echo "== GPU =="
  nvidia-smi || echo "nvidia-smi not found: training runs on the CPU"
  "$PY" -c "import torch; print('torch', torch.__version__, 'CUDA:', torch.cuda.is_available())"
} 2>&1 | tee "$LOG"
set +e
"$PY" -m neural_start models --out "$OUT" --models kpb,tpb --train-count 1200000 \
  --test-count 3000 --big-budget 60 2>&1 | tee -a "$LOG"
STATUS=${PIPESTATUS[0]}
set -e

# What to bring back: report, summaries, nets, test predictions and logs; not the data.
STAMP="$(date +%Y%m%d_%H%M%S)"
PACK="$WORK/${RUN}_$STAMP.tar.gz"
(cd "$WORK" && tar -czf "$PACK" --exclude="$RUN/*/data_*" --exclude="$RUN/*/examples_*" "$RUN")
if cp "$PACK" "$HERE/" 2>/dev/null && sync; then
  echo
  echo "Copied to the USB stick: $(basename "$PACK")"
  echo "Eject the stick in the file manager before pulling it out."
else
  echo
  echo "Could not write to the USB stick. Copy by hand: $PACK"
fi
exit "$STATUS"
