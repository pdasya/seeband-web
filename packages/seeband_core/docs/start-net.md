# Start net for explicit DPB

`start_net` runs a neural net that proposes explicit DPB band layouts from measured curves, and
`neural_band_fit` uses its proposals in place of the grid of band 2 layouts in the app's nested
DPB fit (`band_parameters_from` "nested", S + ρ and S + ρ + R_H). The two-step fit, its χ² and the
test that keeps band 2 are the core's own: the net only chooses where the fits start. Δ and m₂/m₁
are estimated when their range (`band_2_range`) closes on every side inside the search range, within
0.05 eV and a factor of 1.4 of the choice, no fit the search made is a better layout than the choice, and none
as good (inside the χ² window) lies outside that range. `NestedGrid.window` is the range and
`window_open` says which of its ends were not found. `NestedGrid.proposals` counts the net's
layouts, 0 when it gave none. Where Δ or m₂/m₁ was free and is not determined, `NestedGrid.open_reason` says which of
these conditions failed, where the search shows it.

The same samples give the start on loading data (`smart_start.net_start`, `source` "net"): the one
with the lowest χ² on S (and R_H), with ρ setting only A or F, which it scales as 1/A exactly, so
the best scale in log space is closed-form. Explicit DPB has no quick pre-fit any more.

## What the net is

A conditional normalising flow (neural spline flow, zuko 1.6) on an encoder of the curves, run
here with numpy from `data/start_nets/dpb.npz` (float32 weights, the targets' mean and standard
deviation, and the layout of the inputs and targets).

- Inputs: up to 80 points per quantity of log10 T and S/(k_B/e), log10 ρ about its mean, and
  asinh(R_H / median |R_H|); the T range, whether ρ and R_H are given, their scales; the
  configuration, the scattering law (acPh, acPhDis, dis, ionized), the fit mode and ln n₁, ln n₂
  over ln 12. Grain-boundary laws are read as their base law.
- Targets: band offset (eV, a depth for VB + VB), log10 m₂/m₁, the filling (μ at 300 K from the
  intrinsic level for VB + CB, else from the innermost majority edge, in 3·asinh units of
  k_B·300 K), log10 B (G for dis), log10 C and log10 D; and the probabilities of the two VB + CB
  branches, no net carriers and touching bands. Only Δ, m₂/m₁, the filling and B become
  starts; G, C and D are not used.
- Each proposal keeps held values and stays inside the bounds of the request. Where a held Δ or
  m₂/m₁ replaces the net's, μ(300 K) stays; where a bound moves one, E_F(0) stays and μ(300 K)
  follows. With E_F(0) as the parameter, it stays in both cases. The level then goes into its own bounds. A proposal without net carriers takes the
  intrinsic level of the layout it ends in, unless a held level or its bounds exclude it. m₁ comes
  last, from R_H at the values proposed (under the base law with grain boundaries).
- The start on loading data also tries each moved sample with the net's own n − p in the moved
  layout, as a conduction band moved up would lose its electrons at the old level. The start's χ²
  on S (and R_H) chooses.
- A fit takes 32 seeded samples (seed 0), and up to 8 more on a VB + CB branch whose probability
  is between 0.2 and 0.8. The same curves always give the same proposals.

## How it was made

- Data: 1.2 million synthetic structures (seed 1) from this core's explicit DPB, one to three
  windows each, with the noise and point masks of the training tool. Points with ρ above
  10 Ω·m or |S| above 2 mV/K are left out as unmeasurable. Metals are outside it: n − p reaches
  about 2·10²⁷ m⁻³.
- Training: `tools/neural_start` on the branch of PR #412, run `pilot2` on 18.12.2026 (commit
  `bc9e0ed`), variant `flow`, 19 epochs, best validation loss 0.189, on an RTX 2000 Ada.
  Exported with `neural_start.numpy_net.export` (commit `36bd1d16`). SHA-256 of `dpb.npz` starts
  `7bdf68a8b7e109e3`.
- `tests/data/start_net_torch.npz` holds the trained torch net's samples and branch probabilities
  on six synthetic windows and fixed draws; numpy reproduces them to 1e-6 (probabilities) and
  1e-4 (samples, target units), and the test allows 1e-5 and 1e-3.

## Checks before it replaced the grid

Synthetic (480 held-out windows of seed 2, the site's path from the 5-point pre-fit, the best
known minimum within 4·max(1, χ²/ν)): the net finds it in 478 (99.6 %), the grid in 431 (89.8 %);
+9.8 points, 95 % interval +7.1…+12.7. With R_H: 99.5 against 83.6 % of 183 windows. Median time
23.5 s against 20.1 s.

Published samples (the 60 explicit DPB fits of the fit benchmark, this core): physics score 79.8
with 4 hard failures and no false confidence, against 79.46 and 4 for the grid; 5 fits better,
4 worse by the benchmark's gate. Where two band 2 layouts lie within the χ² window of each other
(undoped Mg₂Si, 0.37 eV × 0.50 against 0.45 eV × 1.26, χ² of S and R_H 54.4 against 57.1), which
one the 32 draws reach is chance (the torch net's own draws found the other, and scored 79.52
with 3 hard failures); Δ and m₂/m₁ are then not determined.

## Limits

- The net knows the laws and modes it was trained on; others get no proposals, and the fit then
  starts from the current values and the one-band fit, and says so.
- It was trained with a band offset that does not change with T; with a held slope it still reads
  the curves as if Δ were constant.
- Where its proposals miss a minimum, nothing else looks for it: there is no fallback search.
- A second valley as good as the choice is seen only if the search fitted a point in it.
- Resistivity must be positive and every point finite for the net to read the curves.
