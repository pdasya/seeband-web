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

Phase 1 pilot (needs torch and zuko; `python -m neural_start pilot`):

- `features.py`: windows -> net inputs (scale-free S, log ρ, asinh R_H) and targets per
  configuration, with masks and the D = 0 / E_g = 0 branches; effective fit mode per window.
- `nets.py`: kernel-grid encoder + CNN; heads mlp, mdn, flow (zuko NSF), flow_no_rho; noise.
- `train.py`, `evaluate.py`: training with a time budget; structure recovery and calibration.
- `fitcheck.py`: fits by the core on noisy test windows: the app path (Smart start + nested
  grid) vs net candidates -> Refine of the best 3 vs Refine from the truth.
- `pilot.py`: data -> ladder 10k…300k -> variants -> evaluation -> `report.md`; resumable.
  `--ladder c`: flow_c only over the sizes; nets copied to `nets/<name>_old` are evaluated and
  fitted as controls.

Band offset slope (generator 0.2.0, core PR 445): each structure draws α of
Δ(T) = Δ₃₀₀ + α(T − 300 K) from its own stream (0 with probability 0.5, else uniform within
±5e-4 eV/K), so the structures, windows and points equal those of generator 0.1 when α is off
(`generate(..., slope=False)`). flow_c takes α as a condition (given in 70 % of training windows,
else unknown). In the fit stand the net and truth arms hold the window's α and fill by μ(300 K);
the app arm fits as the site does (α = 0, E_F(0)); `*_unknown` nets get no α and fit with α = 0.
Every vector is scored under the α it was fitted with.

KPB and TPB (`composition_gen.py`, `kpb.py`, `tpb.py`; `python -m neural_start models`) have their
own version, `COMPOSITION_VERSION`. Each version's data, examples and nets live in
`OUT/<model>/<version>/`, so a new version starts from new data. A finished net is reused only for the same size and training settings; other settings stop the run. `composition_checks.py` compares the
curves with the site's fit model before any data are made; `boltzmann.py` is the independent
calculation the tests use. A window that loses its resistivity is dropped, which thins out lightly
doped structures in the modes with resistivity.

Run from the repository root:

```
PYTHONPATH=tools/neural_start uv run python -m neural_start all --count 1000 --out /tmp/ns
```

Offline bundle for an x86_64 Linux machine without internet:
`bash tools/neural_start/bundle/build_bundle.sh OUT_DIR` (needs uv and internet), then on the
target machine `bash run.sh [count]` (see `bundle/README.md`, in Russian). With `--train` the
bundle also holds torch (CUDA 12.8) and `train.sh`, which runs the pilot (`bundle/README-train.md`).
