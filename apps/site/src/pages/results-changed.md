---
layout: ../layouts/Prose.astro
title: Results that changed · SeeBand
description: Corrections that change SeeBand Web results compared with the desktop SeeBand, and why.
---

# Results that changed

Since P35, a verified DPB fit with resistivity under ionized impurities or
mixed acPhDis scattering can return different parameters. Its S and ρ stages
had moved away from their common solution with every sweep, so such fits ran
out of budget or stopped with B, C or D at a bound. When the sweeps stop
shrinking, the next one now starts from a combination of the last sweeps. On
noise-free synthetic data the displaced ionized fits now recover the truth to
5.5 × 10⁻⁷. acPhDis from starts 5 % off can still return `converged` with B
and D at their bounds and 1–3 % residuals; such a result is not a recovery.
The objectives, bounds, tolerances and convergence checks are the same, and
acPh and dis fits are unchanged where their sweeps contract, as on #265's
sample. See
[the sweep fixed point](https://github.com/pdasya/seeband-web/blob/main/packages/seeband_core/docs/verified-sequential-fit.md#sweep-fixed-point-p35).

Core `0.4.2` restores mixed acoustic phonons and alloy disorder (`acPhDis`)
as a separate choice alongside ionized impurities in SPB and DPB. Mixed
scattering uses A and C in SPB, and A, B, C and D in DPB modes with
resistivity. C and D are dimensionless crossover temperatures divided by
300 K. Mixed S-only ignores these transport parameters. Saved mixed
sessions retain their mechanism and transport controls when reopened or
converted to explicit bands. Existing ionized results keep their mechanism.
See [the scattering conventions](/conventions/#scattering).

Core 0.4.1 adds a manual relative B to explicit ionized DPB S-only. The default B = 1 reproduces earlier S-only curves. In the resistivity modes the default bounds on B expand from [0.9, 1.1] to [0, 10000]. A new fit may reach a different minimum; at fixed parameters those curves retain their previous values. See [the physical assumptions](/conventions/#ionized-impurities-in-explicit-dpb).

Core `0.4.0` supports any pair of valence or conduction bands with a
positive mass ratio. In a new sample, choose the two band types and set or fit the
zero-temperature Fermi energy. The model calculates the electron excess at
each trial. Saved fixed-density sessions retain their specified excess
when a mass or band offset changes. Converting an older signed-mass session
uses its original Fermi energy and the confirmed mass and valley counts.
[Conventions and model](/conventions/).

The P18 development version also corrects a band-edge integration error in
acoustic and alloy-disorder Hall curves. For the CB+CB disorder reference
case at 800 K, the earlier P18 revision gave −7.038047602 × 10⁻⁶ m³/C.
The independent two-band reference gives −7.038039356 × 10⁻⁶ m³/C.
The regression test requires agreement within a relative error of 10⁻⁷.

Core `0.3.0` replaces the public mixed acPhDis option with ionized impurity
power-law transport (lambda=2) for SPB and DPB. S, rho, Hall and electronic
thermal conductivity use the same approximation. Historical mixed results
are not equivalent to the new mechanism. See [the formulas and limitations](https://github.com/pdasya/seeband-web/blob/main/packages/seeband_core/docs/ionized-impurities.md).

Core `0.2.0` changes the default fitting algorithm to `verified-sequential-v2`.
It preserves staged absolute objectives and physical kernels while correcting
numerical stage solution, consistency and iterative DPB coordinates. Explicit
`legacy-sequential-v1` remains available for reproduction. New and historical
parameter vectors need not agree; numerical convergence, residual adequacy and
parameter identification remain distinct. See [P19/P6](https://github.com/pdasya/seeband-web/blob/main/packages/seeband_core/docs/verified-sequential-fit.md).

The following corrections change results from earlier web versions. Core
documentation linked below records the formulas, scope and validation evidence.
These are targeted corrections, not claims that every result is physically
valid or matches the desktop.

| Change                                                  | Before                                                                                                                                                                 | After                                                                                                                                                        | Evidence                                                                                                                                                                             |
| ------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| P2 (#81), DPB Hall prefactor                            | The Hall coefficient used half the corrected prefactor.                                                                                                                | At unchanged parameters, R<sub>H</sub> doubles. At fixed measured R<sub>H</sub>, unconstrained m₁ increases by 2^(2/3) and inferred carrier density doubles. | [DPB Hall prefactor](https://github.com/pdasya/seeband-web/blob/main/packages/seeband_core/docs/dpb-hall-prefactor.md)                                                               |
| P3 (#82), acPhDis C and D curve scales                  | Derived conductivity, thermal conductivity and per-band curves used inconsistent C and D scales.                                                                       | Convert dimensionless C and D to temperature scales at 300 K, consistently with resistivity.                                                                 | [Curve availability and scale identities](https://github.com/pdasya/seeband-web/blob/main/packages/seeband_core/docs/curve-availability.md)                                          |
| P4/P12 (#83, #103), SPB Hall                            | SPB S + ρ + R<sub>H</sub> was disabled and Hall calculations used stale Fermi energy.                                                                                  | The mode is enabled; Hall curves and fits use μ(T).                                                                                                          | [SPB Hall correction](https://github.com/pdasya/seeband-web/blob/main/packages/seeband_core/docs/spb-hall-fit.md)                                                                    |
| P5 (#84), DPB acPhDis convergence                       | Fits could stop when only one parameter group converged.                                                                                                               | Both parameter groups must converge; zero and nonfinite changes are handled explicitly.                                                                      | [DPB convergence correction](https://github.com/pdasya/seeband-web/blob/main/packages/seeband_core/docs/dpb-convergence.md)                                                          |
| P6 (#85), DPB S-only degeneracy                         | S-only fitting and drawing applied degeneracy differently to the public mass ratio R.                                                                                  | Both convert R to the low-level model ratio R/N once; public values and bounds remain in R.                                                                  | [DPB S-only degeneracy correction](https://github.com/pdasya/seeband-web/blob/main/packages/seeband_core/docs/dpb-s-degeneracy.md)                                                   |
| P7 (#86), interpolation support                         | Requested fit ranges could generate synthetic interpolation points outside measured temperature coverage.                                                              | For measurements spanning 25–750 K and a request of 50–800 K, interpolation uses 50–750 K, or 35 points.                                                     | [Interpolation support](https://github.com/pdasya/seeband-web/blob/main/packages/seeband_core/docs/interpolation.md)                                                                 |
| P11 (#102), DPB acPhDis Seebeck                         | Every point could use the weight of the final grid temperature.                                                                                                        | Use the weight at each temperature; total S equals the sum of its weighted band contributions.                                                               | [Pointwise mixed-scattering weight](https://github.com/pdasya/seeband-web/blob/main/packages/seeband_core/docs/dpb-acphdis-weight.md)                                                |
| P13 (#104), DPB longitudinal weights                    | Negative signed mass ratios could produce negative longitudinal weights or NaN.                                                                                        | Use positive mass-magnitude weights across DPB scattering modes; retain signed carrier density and Hall signs.                                               | [Positive DPB weights](https://github.com/pdasya/seeband-web/blob/main/packages/seeband_core/docs/dpb-positive-weights.md)                                                           |
| P14 (#105), Fermi integrals in core 0.3.1               | Fermi-integral rounding could make low-temperature transport nonfinite and stop some fits.                                                                             | Stable moments preserve dilute-band ratios and symmetric Hall cancellation. The revised density solve and derivatives change some fit endpoints.             | [P14 comparisons and limits](https://github.com/pdasya/seeband-web/blob/main/packages/seeband_core/docs/golden-results.md#stable-fermi-integrals-p14)                                |
| P16 (#107), held-E<sub>F</sub> gap search in core 0.3.2 | A Seebeck-stage gap fit from its upper bound with E<sub>F</sub> held could stop at the bound or in the onset layer below it, or fail at E<sub>F</sub> = E<sub>g</sub>. | The bounded gap interval is searched first with the true objective; the derivative at E<sub>F</sub> = E<sub>g</sub> uses the equal one-sided plateau limit.  | [Gap fitted with the Fermi energy held](https://github.com/pdasya/seeband-web/blob/main/packages/seeband_core/docs/verified-sequential-fit.md#gap-fitted-with-the-fermi-energy-held) |
| P17 (#108), band diagram in core 0.3.3                  | The E(k) diagram was a sketch that did not follow E = ħ²k²/(2m) in any stated units.                                                                                   | Local parabolic bands with k in nm⁻¹ and signed single-valley masses; without Hall data the curvature takes a band-1 mass of mₑ and says so.                 | [Band diagram](/conventions/#band-diagram)                                                                                                                                           |

Core `0.1.0` includes the landed P2–P7 corrections listed above. Core `0.1.1` additionally includes P8: a checked signed chemical-potential
solve, stable negative F₁/₂ tail and rejection of analytically invalid optimizer
trial points. Invalid starts and uncertifiable density roots fail explicitly.
P14 addresses the transport underflow that remained after P8. See the
[P14 validation](https://github.com/pdasya/seeband-web/blob/main/packages/seeband_core/docs/golden-results.md#stable-fermi-integrals-p14)
and the
[solver contract](https://github.com/pdasya/seeband-web/blob/main/packages/seeband_core/docs/chemical-potential.md).
Core `0.1.2` adds P9: neural-net selection uses the actual minimum and maximum
temperatures, and paired rows are sorted on a copy before preparing the input.
Direct callers sending unsorted rows can receive a net or a different net
compared with earlier versions. Parsed web uploads are already sorted, so
this correction leaves their initial values unchanged. Estimates remain
starting values without a known error bar; no measurements are removed or
averaged.

Core `0.1.3` adds P11: total DPB mixed-scattering Seebeck uses its pointwise
band weight in the fit, curve and RMSE paths. Other numerical and model
limitations remain. The evidence linked above records changed example fits.

Core `0.1.4` adds P13's positive longitudinal DPB weights and branch-preserving
fit bounds. Physical-limit tests and synthetic fit recoveries cover both mass signs. Neural guesses are not validated for every corrected
branch.

P10 adds result-version and provenance metadata only; it does not change
formulas or fitting. Core version `0.1.0` is the first traceable version.
Earlier results reporting `0.0.0` may represent different corrected states,
and a missing version remains unknown. Human physicist confirmation and the
desktop parity gate (#71) remain open. Author review #80 was closed at the
project owner’s request; author contact and confirmation remain pending.
No sample-specific fitting claim is made here.
