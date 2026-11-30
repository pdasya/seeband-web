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

## The wide exploration envelope (P31, #261)

A second study on 2026-11-30 ran 19,488 curves at the corners of the wide
exploration preset: SPB with |m| = 0.005 and 100 mₑ and E_F from −8 to 8 eV;
legacy DPB with |m₂/m₁| = 0.001 and 1000, gaps from −5 to 5 eV, m₁ = 0.005 and
100 mₑ, N₂/N₁ = 6; explicit VB+CB, VB+VB and CB+CB with offsets up to ±5 eV;
the extreme A, F, B and G of the preset; all four scattering laws; 2 to 1500 K.
Nothing raised outside the known domains: E_F on the wrong side of the SPB edge,
legacy VB+VB with E_F above both band tops, and explicit E_F outside the
allowed carrier type, all with no carriers to solve for, as at the default
ranges. The only partial curves were E_F in a 1–5 eV gap with E_g/2k_BT ≳ 745 (below about 8 K for a 1 eV gap and 40 K for 5 eV), where both
populations fall below binary64: ρ and R_H are null with `no_carriers`, as N4,
and every value that is not finite is one of those points. Fits of the demo
data with every bound at its preset run, and stops on a bound are flagged.

These checks measured accuracy, not only finiteness. The tests hold each one
to the stated tolerance; the measured errors are smaller.

| Check                                                                                                     | Range                                 | Measured    | Test holds |
| --------------------------------------------------------------------------------------------------------- | ------------------------------------- | ----------- | ---------- |
| Fermi integrals, orders −1/2 to 7/2, against 60-digit mpmath                                              | η ≤ 3·10⁵, for example 13 eV at 0.5 K | ≤ 5·10⁻¹⁵   | 10⁻¹²      |
| SPB S at E_F = 8 eV against (π²/3)(k_B/e)/η_μ; past η = 40 the curve uses this limit, so this checks μ(T) | η = 10³ to 3·10⁵                      | ≤ 1.3·10⁻¹² | 10⁻¹¹      |
| Band quadrature S and L, λ = 0 and 2, against their degenerate limits, whose corrections are O(η⁻²)       | η = 10⁵ and 3·10⁵                     | ≤ 6·10⁻¹⁰   | 2·10⁻⁹     |
| DPB with band 2 5 eV away against SPB                                                                     | E_F −0.05 and −1 eV, 2–1500 K         | ≤ 3·10⁻¹³   | 10⁻¹²      |

Below η ≈ −38 the integrals use their closed form, exact in scaled form, and a
population below binary64 leaves null points named `no_carriers`. The core
takes any T > 0, so |η| has no upper limit as such; 3·10⁵ covers the preset at
0.5 K.

Not checked for accuracy, only for crashes and values that are not finite: the
two-band μ(T) where n and p nearly cancel, S and R_H where the band
contributions cancel, and the two-band κ and Lorenz number. The μ(T) residual
is certified relative to n + p, so near compensation a net quantity can lose
its relative accuracy and stay finite. So no η threshold is set: nothing found
calls for one, but these cases are not shown to be accurate either.

This is numerical reliability only. A parabolic band with a constant mass
several eV from its edge, or a Fermi energy beyond about 1 eV, describes no
semiconductor this model is meant for; such a fit can converge and mean nothing. The scripts and
results are in the project's `limits-study/p31` folder, and
`tests/test_exploration_bounds.py` and `tests/test_fermi_integrals.py` keep
the checks of the table.

## Physical limits

Parabolic constant-mass bands (Kane nonparabolicity in narrow gaps), a
temperature-independent gap, a carrier excess fixed at T = 0 (no freeze-out or
defects), one power-law τ(E) per band (acPh below Bloch–Grüneisen, screened
ionized impurities, interband scattering), Boltzmann transport (k_F ℓ ≲ 1),
weak-field isotropic Hall (μB ≳ 1, anisotropic valleys), exactly two bands, and a
homogeneous single phase. A sample outside these can fit badly, or fit well with
meaningless parameters; both are results. See the
[Conventions page](../../../apps/site/src/pages/conventions.mdx#model-limitations).
