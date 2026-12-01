# Transport and fit audit matrix

P32 (#262) keeps the SPB/DPB audit of 20 November 2026 as a regression check. Every
registered model, fit mode and scattering law is compared with an independent reference on
declared synthetic inputs. The results are versioned in
[`p32.json`](../tests/fixtures/physics/p32.json), for the release-status table in #191.

- Reference and inputs: [`scripts/audit_matrix.py`](../scripts/audit_matrix.py). Its reference
  section imports nothing from `seeband_core`: adaptive `scipy.integrate.quad` of the
  unnormalised Fermi integrals, a bracketed `brentq` charge balance for μ(T), the Putley sum for
  two-band Hall, and CODATA 2022 constants from `scipy.constants`. The rest of the script takes
  the registry, mode defaults and `partial_curve` from the core to build and run the requests.
- What agreement means: the reference re-derives the numerics but encodes the same documented
  conventions, including B/|r| as the band-2 weight for every law, the implicit weight 1 of the
  S-only modes, acPhDis falling back to acPh there, and the per-valley m₁ in the Hall sum.
  Agreement shows that the code implements those conventions, not that they are physically
  right.
- Checks: [`tests/test_audit_matrix.py`](../tests/test_audit_matrix.py), 284 cases in about 6 s
  on 8 workers.
- Regenerate the file with `uv run python packages/seeband_core/scripts/audit_matrix.py`
  (about 2.5 min, mostly the all-free fits). It records the parent commit, whether the core
  source differed from it, the versions of Python, NumPy and SciPy, units, the temperature
  grid, tolerances, inputs, per-quantity errors and fit diagnostics. The test checks the
  file's inputs and outcomes against the matrix, not its recorded numbers, which depend on the
  platform; the numbers are recomputed by the tests themselves.

All inputs are synthetic and noise-free. The counts below measure this design only.

## What is verified

Public `calculate` curves, 12 temperatures from 50 to 1000 K, on 3 SPB and 8 DPB cases:

| Mode           | acPh | dis | acPhDis | ionized |
| -------------- | ---: | --: | ------: | ------: |
| `spb_s`        |  3/3 | 3/3 |     3/3 |     3/3 |
| `spb_s_rho`    |  3/3 | 3/3 |     3/3 |     3/3 |
| `spb_s_rho_rh` |  3/3 | 3/3 |     3/3 |     3/3 |
| `dpb_s`        |  8/8 | 8/8 |     8/8 |     8/8 |
| `dpb_s_rho`    |  8/8 | 8/8 |     8/8 |     8/8 |
| `dpb_s_rho_rh` |  8/8 | 8/8 |     8/8 |     8/8 |

At 7136b58 the largest discrepancies were 8.2 × 10⁻¹³ of the curve scale for S,
1.6 × 10⁻¹³ relative for ρ and 1.5 × 10⁻¹³ of the curve scale for R_H. The check allows
10⁻⁹ relative plus 10⁻¹⁰ of the curve scale, so a change of convention or formula, which
moves a curve by more than 10⁻³, fails it. S and R_H are compared with that absolute term
because they cross zero; on the exactly compensated case both are 0 to within 10⁻¹⁵ V/K and
10⁻²¹ m³/C.

The cases cover a hole and an electron SPB band, degenerate and nondegenerate; VB+CB with a
gap (hole and electron doped), overlapping, exactly compensated (equal masses and weights) and
nearly compensated (unequal masses); two valence bands with band 2 below and above band 1;
unequal masses m₁ ≠ 1, |m_eff| ≠ 1; and N₁ = 2, N₂ = 6 valleys.

Also checked through the public curves:

- μ(T) against the independent charge balance to 10⁻¹⁰, and the DPB carrier densities per
  band, signed n − p, to 10⁻⁹.
- Signs of S and R_H for holes and electrons, ρ > 0.
- Limits of each law. Degenerate (E_F/T ≥ 100): S = −s π²(λ + 1) k T / (3 e E_F),
  ρ ∝ T for acPh, constant for dis and ionized, ∝ 300 K · C + T for acPhDis, and
  R_H n e = 1. Nondegenerate (η < −14): S = −s (k/e)(λ + 2 − η) and
  R_H n e = Γ(2λ + 3/2) Γ(5/2) / Γ(λ + 2)², that is 3π/8 and 315π/512.
- Parallel channels: band contributions sum to S, band conductivities to 1/ρ, and DPB with
  an empty band 2 equals SPB with band_mass = −m₁ in S, ρ and R_H to 10⁻⁹.
- Agreement across modes: S is the same in all three modes of a model, and ρ in both
  resistivity modes, when B = G = 1 and C = D, the implicit weights of the S-only modes.
- Changes that must show: a 1 % change of each fitted parameter moves a fitted quantity by
  more than 10⁻⁶ of its scale in every mode. In S-only modes acPh, dis and acPhDis give the
  same S (all have λ = 0) and ionized differs; with ρ every pair of laws differs. The size of
  an SPB mass leaves S and ρ unchanged, as documented, and scales R_H by |m|^(−3/2); its sign
  flips S.

## Domain outcomes

Through `partial_curve`, the API's path, each pinned case has one of four outcomes:

| Outcome             | Meaning                                                            | Pinned cases                                                           |
| ------------------- | ------------------------------------------------------------------ | ---------------------------------------------------------------------- |
| `invalid_domain`    | rejected before any value: no finite μ root, or zero mass          | SPB electrons with E_F < 0; SPB m = 0; VB+VB with E_F above both edges |
| `not_representable` | a quantity is null (`no_carriers`, `non_finite_result`), S remains | wide gap at 0.5–2 K (N4); A = 0 in SPB and DPB ionized (N5)            |
| `numerical_failure` | a quantity is null with `calculation_failed`, or a raise           | none at present                                                        |
| `success`           | every value finite, ρ > 0                                          | an SPB ionized and a DPB dis case                                      |

A successful HTTP response alone is not counted as success. The arithmetic failures of the
original audit (#105, #263, #264) are fixed, so no pinned case is a numerical failure now. A
new one belongs in `DOMAIN_CASES` with that expected outcome until it is fixed.

## Fits

On noise-free public curves of `spb_hole` and `dpb_gap_hole`, one parameter per mode is freed
from a start 5 % off truth, the others held at truth: E_F (`spb_s`, `spb_s_rho`, `dpb_s`),
band_mass (`spb_s_rho_rh`), band_gap (`dpb_s_rho`) and m₁ (`dpb_s_rho_rh`). All 24
converge with `verified-sequential-v2`, at most 8.9 × 10⁻¹⁶ from truth, none at a bound.
This tests conditional recovery only.

Joint recovery is not claimed. The file records, without asserting, all-free fits from
alternating ±5 % starts, as in #265. Since P35 all SPB and `dpb_s` fits, and DPB acPh,
dis, acPhDis and ionized in S + ρ and S + ρ + R_H, recover truth to 10⁻⁶ or better with no
bound active, except DPB dis in S + ρ + R_H, which stops at `iteration_limit` (sweep budget)
with parameters within 3.4 × 10⁻⁵. Before P35, at 7136b58, DPB acPhDis returned `converged`
with B and D at their bounds, D 186 % from truth and an S residual of 10 % relative L2, and
DPB ionized returned `converged` with B at a bound, B 10 % and m_eff 4.3 % from truth. Their
plain sweeps moved away from the solution; see
[Sweep fixed point](verified-sequential-fit.md#sweep-fixed-point-p35). A converged status is
a certificate of conditional stage optima, not of a correct or unique inverse; identifiability
is #180 (P23).

## Not covered

Real samples, noise, the explicit band parameterizations, Lorenz and κ curves (checked in
their own tests), temperatures below 50 K except the pinned domain cases, and the physical
validity of the shared conventions above. The ionized DPB band weight follows the
phenomenological B/|r| (#247); B/|r| for dis and acPhDis and the unit weight of the S-only
modes have had no separate physical confirmation. The sensitivity check catches a parameter
with no effect at all, not a weakly determined one, and is not an identifiability test.
