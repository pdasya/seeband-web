# Neural start: synthetic data generator (phase 0)

Generator of synthetic explicit-DPB curves for the neural start-value net (plan v3.1 in the
project files, `neural-start/neural-start-plan-v3.md`). It uses `seeband_core` only and is not
part of the app.

- `priors.py`: structures (VB+CB, VB+VB, CB+CB), scattering, fit modes and measurement windows.
- `simulate.py`: curves at measured temperatures through `explicit_curves`, with a reason per point
  (ok, solver, no_carriers, unmeasurable, overflow); one failing point does not drop its window.
- `labels.py`: targets in float64: μ(300 K) filling coordinate per configuration, asinh(D~), exact
  D = 0 flag, μ300 -> D round trip with `resolve_compensation=True`.
- `generate.py`: npz shards; structure `i` is seeded by (seed, i), so the data do not depend on
  the process count.
- `checks.py`: self-checks (generator vs the fit's fast model, E_F route vs D route, batch vs
  single point, compensation, failing point, weak Hall, label round trip, determinism).
- `report.py`, `profile.py`: loss report by class and temperature; speed at 1…N processes.

Run from the repository root:

```
PYTHONPATH=tools/neural_start uv run python -m neural_start all --count 1000 --out /tmp/ns
```

Offline bundle for an x86_64 Linux machine without internet:
`bash tools/neural_start/bundle/build_bundle.sh OUT_DIR` (needs uv and internet), then on the
target machine `bash run.sh [count]` (see `bundle/README.md`, in Russian).
