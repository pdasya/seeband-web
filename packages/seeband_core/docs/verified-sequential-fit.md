# Verified sequential fitting (P19/P6)

Core `0.2.0` made `verified-sequential-v2` the default, and it is now the only
SPB and DPB method: `legacy-sequential-v1`, the core 0.1.4 fitting path, was
removed. The result records the algorithm that ran. The app opens a historical
session whose fit was legacy, or names no method, without that fit result.

## Preserved scientific contract

The verified route shares the P13 physical kernels and the P8 density solver.
Carrier branches, input values and held parameters are retained. Each stage
still minimizes its unweighted absolute squared residuals, using the existing
scales S × 10⁶, rho × 10⁸ and Hall × 10¹⁰. There is no joint objective, pointwise
relative weighting, logarithmic data transform, robust loss or mass penalty.
The joint estimator and uncertainty choices remain P22/P23.

All verified optimizer coordinates and bounds use public R = m₂/|m₁|. Kernels
receive r = R/N exactly once. This completes the iterative P6 coordinate
correction for the verified route. Explicit legacy reproduction retains its
documented nonunit-degeneracy limitation and warning.

## Numerical stages

For fixed shape parameters, resistivity is rhoᵢ = hᵢ/A. With u = 1/A, its
conditional least-squares solution is

```text
u* = clip((h · y) / (h · h), inverse_amplitude_bounds).
```

The inverse bounds are derived from the original amplitude bounds. This solves
the same resistivity objective; it does not fit conductivity instead. Free
Hall amplitudes have an analogous conditional solution. Held amplitudes keep
their supplied values. A zero-information shape does not determine an amplitude;
a singular or unattained endpoint is reported explicitly rather than replaced
with an arbitrary positive floor.

Free nonzero masses use signed-branch log-magnitude coordinates, preserving the
public bounds; zero-permitted scattering variables remain linear and scaled.
Derivatives use admissible fourth-order stencils checked independently at half
the step, searching both smaller and larger steps to balance truncation and
evaluation noise. Invalid density trials can be rejected; numerical failures
at admissible parameters remain errors. Final checks use the returned vector,
including its exact amplitudes, rather than the previous stage's parameters.
For the DPB acoustic and disorder resistivity stages, P14 differentiates the
normalized shape analytically when the profiled inverse amplitude is interior.
Removing the common gain before differentiating retains the weak relative-band
sensitivity in the near-single-band limit. The derivative is checked against
a 60-digit reference on the recorded D1 inputs. At an active amplitude bound
the stage retains its admissible finite differences.
Conditional objective reductions and independent projected-gradient checks
must support convergence. A rho update that changes the Seebeck weight therefore
requires another consistent sweep.

Recovery starts are bounded and deterministic. The selected carrier branch and
held values remain fixed. Evaluation and sweep budgets are finite; cycles,
stalls and budget exhaustion are distinct diagnostic reasons. Neither solver
success nor a small change from the starting vector is enough by itself.

One DPB recovery failure was reproduced with the bundled synthetic demo Seebeck
data, acoustic phonons, held `m_eff = 1.2` and `band_gap = 800 K`, and a free
`fermi_energy` starting at `400 K` with default bounds. The doubled seed lands
at `800 K`, exactly the conduction-band edge. At that point the derivative
estimates from scaled steps `1e-5` and `5e-6` differed by about 41% relative to
the smaller-step estimate. The old fit reported `derivative_validation_failure`.
The Fermi-energy derivative is exactly zero on the closed positive gap
interval. When a stage solve leaves a free Fermi energy on that plateau,
the recovery starts from the parameters returned by the solver, including any
updated mass ratio and gap. On each permitted populated side it evaluates up
to 32 offsets, halved toward the edge, using the existing stage objective.
It polishes the best improving probe on each side and retains the lowest-cost
feasible candidate. The final conditional audit repeats the same search.
The finite set of probes and shared evaluation budget define the search coverage.

An optional restart can encounter an inadmissible carrier root or a
derivative that fails validation. Verified Fit discards the failed restart
and keeps evaluating other candidates. An improving probe needs a
validated derivative before retention. If failure in a restart leaves a
material improvement unverified, Verified Fit reports `stalled` and
checks the retained endpoint's predictions and derivatives before
returning it.

On the same demo, a plateau RMSE of
63.136 µV/K falls to 0.8084 µV/K at `fermi_energy ≈ −150.1195 K`, with the
same fit objective, held values and certification thresholds. When the bounds
keep the fit in the gap, the warning still applies: transport does not locate
the Fermi energy there (#107).

With a free gap, a stencil that narrows the gap across the conduction edge
also samples the onset of carriers. Verified Fit keeps the gap stencil on
the intrinsic side when the bounds allow it and still checks refinement at
half the step. This changes the derivative probes while using the original
fit bounds. If Fermi energy remains on the plateau after fitting the gap,
the recovery described above uses the updated stage parameters. Before
polishing another populated-side seed, it checks that the seed's evaluated
cost still improves on the best candidate found so far.

When the gap and Fermi energy are both free and the stage ends just outside
a positive DPB gap, it can also restart on the opposite populated side.
The numerical distance threshold is one nominal finite-difference step.
The restart respects the Fermi-energy bounds and preserves the other
coordinates at its starting point. The conditional audit checks the same
recovery at the final parameters.

Starting the synthetic demo at `band_gap = fermi_energy = 800 K` with every fitted
parameter free gives a Seebeck RMSE of about `0.807 µV/K` in both the
Seebeck-only and sequential Seebeck, resistivity and Hall modes. Both fits
converge at `fermi_energy ≈ −150.17 K` within the fit bounds.

On the same demo, with only `m_eff` held and both energies starting at
`800 K`, the fit now settles at `band_gap ≈ 799.8726 K` and
`fermi_energy ≈ −150.1328 K` with a `0.808359 µV/K` RMSE. A noiseless
conduction-side test from the same start recovers a `650 K` gap and
`1000 K` Fermi energy. A separate intrinsic test recovers a `900 K` gap
while leaving the Fermi energy undetermined.

When both DPB energies are free and coincide exactly at the upper gap bound,
the solver can use an equivalent reference strictly inside the positive gap.
The zero-temperature carrier target and its first derivatives are the same
as at the conduction edge.
The fit checks that the residual vector is identical at the reference before
using it to take shrinking-gap probes or seed the optimizer. The original
endpoint remains a candidate and wins ties. If both energies are free but
no admissible interior reference exists, the original derivative check
still applies and can fail explicitly.

With the demo's gap bounds set to `[300, 800] K`, the same start converges to
`band_gap ≈ 799.8727 K` and `fermi_energy ≈ −150.1328 K`, with a Seebeck RMSE
of `0.808359 µV/K`. The regression checks the bounds during every transport
evaluation, including derivative probes and the terminal audit. With the
Fermi energy restricted to `[500, 3000] K`, recovery instead reaches
`fermi_energy ≈ 800.10156 K` with a Seebeck RMSE of `61.119 µV/K`.
On the same demo, starting the Fermi energy `10⁻⁶ K` to either side of the
`800 K` edge can still fail derivative validation. The same failure can
occur for coincident starts at `1000 K` or `1500 K` when the gap's upper
bound equals the start.

Synthetic DPB Seebeck curves generated with the same mass ratio and gap,
31 temperatures from 50 to 800 K, and Fermi energies 0.05 K or 0.0001 K
outside either edge serve as near-edge regressions. The fits recover those
energies from a 400 K start, including when the generating energy is at the
only accessible outer bound. With all parameters free on the bundled demo,
the start (m₂/m₁ = 1.2, E_g = 800 K, E_F = 0 K) now gives about
0.807 µV/K RMSE. The earlier plateau result gave 48.34 µV/K.

### Gap fitted with the Fermi energy held

A Seebeck stage that fits only the
gap, from its upper bound, with the held Fermi energy at or below that bound,
first searches the finite gap interval with the true objective. Its local solve
could otherwise stop in the onset layer just below the bound, a higher minimum
than one deeper in the interval.

- The search samples 17 evenly spaced gaps, 24 offsets halved toward the
  upper bound, and 24 halved toward the carrier onset at E_g = E_F from each
  side. It then polishes, with at most 16 bounded scalar iterations each, the
  two brackets around each of the three lowest mesh minima. That is at most
  about 190 evaluations.
- The best point found starts the local solve, which the usual derivative
  check and final conditional audit then validate. The original point wins
  ties.
- The search is finite. It can miss a basin narrower than the mesh that lies
  near no mesh minimum, and it certifies no global optimum.
- A gap with no finite lower bound is refused with its own message. Only the
  core API can send one; the web API requires finite bounds.

#### The derivative at the edge

When the held Fermi energy equals the gap at
its upper bound, a shrinking gap moves band 2's edge below E_F, and the true
objective's one-sided difference quotient goes as a + b h^(1/2) + c h, since
band 2's density grows as (E_F − E_g)^(3/2). Its limit a equals the derivative
of the zero-target plateau, on which E_F moves with the gap. The fit certifies
that plateau derivative with the usual half-step check, after checking that
both objectives give the same residual at the edge. A test checks the limit,
extrapolated from three steps, against it. The parameters passed in keep E_F
at its held value on every evaluation; on the plateau's probes only the
chemical potentials follow the moving gap. Below the edge, the h^(1/2) term
means the linear model holds only very close to it at low temperature.

On the bundled demo with `m_eff = 1.2` held and gap bounds `[300, 800] K`, on
one Mac:

| Held E_F | Gap found    | Seebeck RMSE   | Dense profile |
| -------- | ------------ | -------------- | ------------- |
| 800 K    | 799.898412 K | 61.121734 µV/K | 799.8985 K    |
| 799.9 K  | 799.798352 K | 61.124691 µV/K | 799.7985 K    |
| 799 K    | 798.897810 K | 61.151309 µV/K | 798.897 K     |

The dense profile evaluates the model directly over 9,000 gaps; its RMSE is
at most 1e-5 relative above the fit's. Before the search covered E_F below
the bound, 799.9 and 799 K converged at the 800 K bound with 63.135757 µV/K.
The 800 K fit takes about 285 evaluations, against 638 with the earlier
polish of every mesh interval. The same setup recovers noiseless gaps of
`795 K`, `750 K` and `799.9999 K` with RMSE below `10⁻⁴ µV/K`. An exact fit at
the original upper bound is retained.

The 800 K fit takes 2.4 s on the demo's 31 points and 115 s on the same
curve interpolated to 2000 points, the API's largest, against 228 s before
and the API's fit limit of 180 s at the time.

The derivative check can still fail explicitly, with the held Fermi energy
10⁻⁶ K below the bound. The fit then says so; it does not guess. With 10⁻⁴ and 10⁻⁵ K
below and 10⁻⁶ K above, at equal bounds of `1000 K` and `1500 K` (999.9701
and 1499.9988 K), and on the demo curve interpolated to 1000 points, which
all failed before, it now converges.

## Sweep fixed point (P35)

A DPB fit with resistivity repeats its stages: S fits m₂/m₁, E_g and E_F with B held, then
ρ fits B (and C, D or G) with the band parameters held, then R_H fits m₁. One sweep maps the
free vector v to G(v), and the estimator is the fixed point v = G(v), where every stage is
conditionally optimal. The audit after each sweep certifies that point, not the path to it.

Plain sweeps are block Gauss–Seidel. They approach the fixed point only where G contracts.
The S stage absorbs a change of B into the mass ratio and the gap, and the ρ stage then moves
B further. On #265's noise-free sample (R = 1.2, E_g = 450 K, E_F = −180 K, A = 30000 S/m,
B = 0.8, 13 points from 100 to 850 K) the ratio of successive steps is 0.35 under acPh, 0.58
under dis, 1.046 under ionized and about 2.6 under acPhDis. These ratios are measured on
this one sample, not derived from the scattering laws. Under ionized and acPhDis the
sweeps therefore drift from the solution until a budget or a bound stops them; at a bound
the constrained point is a genuine conditional optimum, so such a fit could return
`converged` with B at that bound.

When a step grows, or two in a row shrink by less than 0.9×, the next sweep starts from the
Anderson (type II) combination of the last sweeps, in the stage coordinates (log |m| for
masses, scaled linear values otherwise), with a window of up to the number of free
parameters. For a linear G this is GMRES on v − G(v), which needs no contraction; a unit
test checks it on a map with an eigenvalue of 1.32. The combination is clipped to the bounds,
and one without a finite prediction restarts the window from the last sweep. The
acceleration only chooses where a sweep starts. Objectives, bounds, tolerances, budgets and
the stage audits are unchanged, and a converged result is an audited sweep output. Once on,
the acceleration stays on for the rest of the fit, and a single growing step turns it on, so a
fit whose sweeps contract only after an early transient can use it too. On #265's matrix, no
acPh or dis fit did, and their results are bit-identical to before. There is no separate
safeguard on the step norm or the conditioning of the combination; a combination that does
not help only spends sweeps until the audit, a budget, a cycle check or a bound ends the fit,
each with its usual status.

### Stages that undo one another

A fixed point of the sweeps is not a fit of the data as a whole: each stage holds the others'
parameters, so a later stage can move a shared quantity, such as B, where an earlier quantity
fits much worse, and the next sweep can settle there with every stage conditionally optimal.
At the end of each sweep the fit therefore keeps χ² over every quantity under the documented
default errors (5 % S and ρ, 10 % R_H, the engine's floors, σ from the data so every sweep has
the same σ; S always has its 1 µV/K floor, and a ρ or R_H measured as 0 at every point has no
scale and is left out). An audited end whose χ² is above 2 × the best earlier sweep end, plus
1, is reported `stalled` with the reason `stages_conflict`, not `converged`, with the last
sweep's values (Illia, 2026-12-08). The check applies to every verified fit with more than one
quantity, SPB and explicit DPB as well as legacy DPB.

It says only that a later sweep undid an earlier, better one, not that the earlier one fitted:
on Fe2VAl with S, ρ and R_H the best sweep still misses S by a median factor of about 2.6, and
the stalled BCSO 856 fit (S 5 %, ρ 17 %) is closer to its data than some fits that stay
`converged` (BCSO 859 under dis, χ² ≈ 1.5 × 10⁶). The factor 2 is on total χ², independent of
the number of points, and awaits a physicist's confirmation. On 153 legacy DPB fits of the
Examples from the default start, with E_F then bounded to ±3000 K, the check changed 6: Fe2VAl S, ρ and R_H under all three laws,
and BCSO 856, 858 and 873 S and ρ under acPhDis; the recorded golden D1 call on Fe2VAl changed
too. A fit that settles in a poor conditional optimum from its first audited sweep is still
`converged`, as on the compensated sample of `test_model_limits`, where starts 1e-10 apart end
on the S and R_H plateau, in a corner at the bounds, stalled or at the iteration limit.

On #265's start and bounds matrix, the displaced ionized fits now converge to truth within
5.5 × 10⁻⁷ in 4 to 11 sweeps, where all eight had stopped at a budget up to 36 % off. acPhDis
converges to truth in 6 of 8. From ±5 % with bounds 60–140 % of truth, the accelerated sweeps
still reach B and D's upper bounds, and the fit converges there, with those bounds listed as
active, m₂/m₁ 10 % from truth and residuals of 1.7 % (S), 1.3 % (ρ) and 2.3 % (R_H), as
before; with the start signs swapped it converges with D at its bound. Such a result is a
constrained conditional optimum, not a recovery. Which of several conditional optima a fit reaches still depends on its
start. S + ρ + R_H under dis from ±5 % still reaches the 20-sweep budget, since its sweeps
contract at 0.58× and are not accelerated.

## Result interpretation

Algorithm and diagnostics travel with the API result and exports. Diagnostics
separate numerical termination, conditional-stage consistency, objective values,
evaluation/recovery counts, input-grid residuals and detected unidentified
parameters. Input-grid residuals refer to the data submitted for fitting; with
interpolation enabled these may be interpolated points rather than independent
raw measurements.

Residuals use the same final parameters at each quantity's own input temperatures.
They include absolute RMSE in core units and relative L2 residual when the data
norm is nonzero. A zero signal has no relative L2 value. Numerical convergence
does not establish physical adequacy. Residual adequacy and uncertainty are
`not_assessed`; the verified route supplies no manufactured zero error bars.
Detected structural nonidentifiability is reported, while an empty list is not
a proof of full identifiability. Complete rank/profile inference remains P23.

`stalled` retains a usable endpoint and diagnostics but is not convergence.
`iteration_limit` reports budget exhaustion. Invalid starts and numerical
failures return `failed`. The UI distinguishes numerical settlement from a
successful physical parameter determination.

The existing preview RMSE now evaluates built-in SPB/DPB kernels directly at submitted
measurement temperatures instead of interpolating a plot grid. Its historical
pointwise percentage metric remains separate from fit diagnostics' relative L2.
If a rho/Hall measurement is zero, the core helper returns an unavailable
percentage; absolute fit diagnostics remain meaningful. The existing `/api/calc`
contract rejects submitted zero rho/Hall values, and the web preview excludes
them. Custom registered models without this kernel
evaluator retain their grid-based metric fallback. Full residual UI work remains P21.

## Independent reproductions and validation

Before implementation, a noiseless fixed-shape synthetic DPB disorder stage
returned solver success with relative rho residual 0.159816714. Exact reciprocal
amplitude profiling reduced the same objective to a residual of 8.14 × 10⁻¹⁷;
an analytic amplitude Jacobian also recovered the known solution. Merely changing
`x_scale` did not repair that reproduction.

An ordinary synthetic acPh DPB cycle stopped after seven sweeps. Its returned
parameters gave Seebeck SSE 1235.87210 (µV/K)², while another conditional S fit
gave 0.61020214. This independently motivates final-vector consistency checks.
These are synthetic demonstrations of numerical defects, not fits to measurements.

With the new method's unchanged finite evaluation budget, this outer reproduction
returns `iteration_limit`, with final Seebeck SSE about 0.2103 and rho SSE about
0.03532. Its remaining S-stage optimality check fails, so it does not claim
convergence. Higher-order derivative checks spend more evaluations per sweep;
the evaluation count includes the terminal diagnostic work after the optimization
budget is exhausted.

Historical SiP and D1 endpoints independently show feasible conditional amplitude
improvements under unchanged bounds. Their original captures remain historical
evidence, not required parameter or physical-quality targets for the new method.
Implementation-generated P19 regression evidence must be kept separate from
desktop/P8/P11/P13 captures. Real-data residuals are reported honestly; the
algorithm contains no sample-name conditions or data-specific fit terms.

The separate P19 capture, `tests/fixtures/physics/p19.json` (removed on 2026-12-02, see [golden results](golden-results.md#current-expectations)), reproduced with
`scripts/capture_p19_results.py`, records the following aggregate observations
on the environment named in that file. They are generated observations rather
than portable parameter goldens or physical acceptance targets.

| Recorded input            | Numerical outcome             | Relative L2 S | Relative L2 rho | Interpretation                                                                                              |
| ------------------------- | ----------------------------- | ------------- | --------------- | ----------------------------------------------------------------------------------------------------------- |
| D1 / example 01           | failed: derivative validation | unavailable   | unavailable     | The profiled rho derivative near the G upper bound cannot be certified; this is not a density-root failure. |
| SiP, mixed S + rho        | conditional stages consistent | 61.94%        | 62.46%          | Poor fit remains; intrinsic Fermi energy is explicitly unidentified.                                        |
| Example 03, mixed S + rho | conditional stages consistent | 2.00%         | 17.99%          | Numerical consistency does not establish residual adequacy.                                                 |

D1's separate 1,000-evaluation test reaches a finite endpoint beyond the original
mass-derivative failure. It does not assert default-budget convergence. The
default run still refuses certification when a later derivative fails the
unchanged refinement criterion. No tolerance is relaxed to force that fit.

Focused tests cover the numerical defects and applicable SPB/DPB fit/scattering,
branch, degeneracy, held/free, boundary and zero-information cases. A finite test
matrix does not guarantee a global optimum or unique parameters throughout a
continuous domain. Physical limits, derivative refinement, exact profiling and
legacy reproduction provide independent checks alongside generated regressions.

The owner approved the algorithm and P6 scope before implementation. Independent
agent reviews do not replace human physicist confirmation or the desktop parity
release gate (#71).

The verified demo fit exceeded the previous 60-second API deadline on hosted
Linux. The API now defaults to a configurable 180-second fit deadline, retaining
concurrency and input-size limits. This is an execution budget, not a relaxation
of numerical certification; sufficiently difficult requests can still time out.

## Exact work reuse and test runtime

A fit-local cache reuses successful P8 chemical-potential arrays only for exact
repeated physical inputs. Its key includes model, temperature shape/dtype/order
and values, and the actual mass, gap, Fermi energy and degeneracy arguments,
including their scalar representations. SPB preserves its existing full-mass
versus mass-sign calls. Scattering and transport amplitudes do not change the
density balance. At most 32 arrays of 10,000 points are stored; callers receive
copies, failures are not cached, and larger grids bypass storage.

This cuts inner root work without changing prediction-evaluation counts,
objectives, bounds, derivative checks or iteration budgets. Terminal diagnostics
independently recompute roots without this cache. Optional kernel arguments
default to the original calculation path, preserving legacy calls.

An instrumented fixed-band DPB rho-stage profile kept 106 prediction evaluations while reducing
identical root-array solves from 106 to one: approximately 0.637 to 0.035 seconds
on the recorded local environment. That is a stage-specific result. A complete
SPB fit was almost unchanged (0.930 to 0.910 seconds, identical result); a heavier
DPB core/API test decreased from about 94 to 77 seconds. These timings do not
guarantee the same speedup on every model or machine.

Demo tests share deterministic exact-case fits with deep-copy isolation.
API result and iteration-event assertions inspect one actual core/API pair per
case rather than executing that pair twice. No HTTP response cache bypasses
validation. CI runs golden, remaining core and API tests on independent runners;
the required `Python` gate succeeds only after every test group, static check and
package build succeeds. Verbose test names, slow-test durations and diagnostic
stack dumps expose long-running cases without relaxing their assertions.

## Sources

The exact conditional amplitude solution follows directly from the stated
least-squares problem. SciPy documents the numerical relevance of parameter
scales, derivative approximations, termination reasons and constrained optimality:
[curve_fit](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.curve_fit.html)
and [least_squares](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.least_squares.html).
