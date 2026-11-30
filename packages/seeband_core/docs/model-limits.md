# Where the models break down

A study on 2026-11-29 ran about 68,000 parameter sets through
`partial_calculation.partial_curve`, the path the API uses. It covered SPB, legacy
DPB, explicit VB+CB, VB+VB and CB+CB set by Fermi energy or by n − p, all four
scattering laws, temperatures from 0.5 to 1500 K, gaps and offsets from −3000 to
30,000 K, and valley counts up to 6. Fits of compensated data were run separately.
The scripts are outside the repository. The results are summarized here. The
[audit matrix](audit-matrix.md) (P32) keeps the verified domain and the pinned failure
outcomes as a regression check.

## Fixed numerical failures

| Id  | Case                                                                                           | Was                                                                                                                                                        | Now                                                                                                                                                                                                                    |
| --- | ---------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| N1  | Legacy DPB S + ρ + R_H fit of data with S = R_H = 0, from an asymmetric start                  | The S stage drove m_eff to 2·10⁻³²³; R_H became NaN and the fit failed                                                                                     | The stage optimum is rejected when another quantity is not finite; the fit is `stalled` with `non_finite_prediction`                                                                                                   |
| N2  | Explicit VB+CB fit of the same data                                                            | `DerivativeValidationError` next to mass_ratio = 1: an exact-midpoint shortcut at bit-equal masses and a 10⁻¹¹ K root tolerance left a seam and root noise | A neutral pair solves tanh(log(n/p)/2) = 0 around the midpoint at binary64 resolution, and keeps the midpoint when it balances exactly. A stage whose derivatives cannot be certified reports that, instead of failing |
| N3  | Explicit density, E_F 1–2 K into a band, T ≤ 1 K                                               | Certification failed with residuals of 1.6·10⁻¹² to 10⁻¹¹                                                                                                  | Roots at binary64 resolution; the 10⁻¹² certification is unchanged                                                                                                                                                     |
| N3b | DPB μ a few K from a distant occupied edge, e.g. VB+VB E_g ≈ 5.7·10⁴ K, T ≈ 2.75 K (P34, #264) | 266 of 401 legacy and 99 of 402 explicit temperatures within ±0.1 % failed certification at 1.1·10⁻¹²                                                      | Solved and certified as μ − E_g, which transport reads; residual about 10⁻¹⁶ against an independent polylogarithm root; the 10⁻¹² certification is unchanged                                                           |
| N4  | Wide gap at low T, E_g/2T ≳ 700                                                                | Legacy gave ρ = ∞; explicit raised and also lost S                                                                                                         | ρ and R_H are null with `no_carriers` in both; S is kept                                                                                                                                                               |
| N5  | Ionized impurities, A = 0                                                                      | S was NaN although S does not depend on A                                                                                                                  | S and band weights equal their A > 0 values; L stays undefined                                                                                                                                                         |

A zero amplitude itself stays allowed. It is a model with no conduction, so ρ is
null with `non_finite_result`, as the API tests require.

## Correct results that carry no information

| Regime                                                   | Result                                                                                        | Consequence                                                     |
| -------------------------------------------------------- | --------------------------------------------------------------------------------------------- | --------------------------------------------------------------- |
| VB+CB, equal masses, valleys and weights, E_F in the gap | S = R_H = 0 exactly                                                                           | E_F and m1 are not determined (`fermi_energy_in_gap`)           |
| VB+CB, any masses, E_F in the gap                        | Identical curves for every in-gap E_F                                                         | Fit n − p instead                                               |
| Overlapping VB+CB, equal masses, λ = 0                   | \|S\| < 10⁻²² V/K at 0.5–5 K for E_F = −200 K in a 3000 K overlap, while R_H = −7.4·10⁻⁹ m³/C | Low-T S does not constrain E_F                                  |
| VB+CB, equal masses, N2/N1 = 6, intrinsic                | S = −(k_B/2e) ln 6 ≈ −77 µV/K at every T, R_H = 0                                             | R_H = 0 needs equal mobilities only                             |
| m_eff → 0                                                | ρ ∝ m_eff, R_H ∝ 1/m_eff; m_eff = 10⁻¹² gives R_H ≈ −2·10¹⁴ m³/C                              | An empty band of vanishing mass dominates σ (`collapsed_m_eff`) |
| m_eff bounds −3 to 3                                     | The interval contains 0, and the sign selects VB+CB or VB+VB                                  | Crossing 0 changes model; explicit bands fix the configuration  |

With mass_ratio = 1 + δ, S and R_H scale linearly in δ from 10⁻¹² to 10⁻³ in both
parameterizations.

## Physical limits

Parabolic constant-mass bands (Kane nonparabolicity in narrow gaps), a
temperature-independent gap, a carrier excess fixed at T = 0 (no freeze-out or
defects), one power-law τ(E) per band (acPh below Bloch–Grüneisen, screened
ionized impurities, interband scattering), Boltzmann transport (k_F ℓ ≲ 1),
weak-field isotropic Hall (μB ≳ 1, anisotropic valleys), exactly two bands, and a
homogeneous single phase. A sample outside these can fit badly, or fit well with
meaningless parameters; both are results. See the
[Conventions page](../../../apps/site/src/pages/conventions.mdx#model-limitations).
