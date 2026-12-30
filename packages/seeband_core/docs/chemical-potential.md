# Checked chemical potential (P8)

All SPB and DPB chemical-potential, Fermi-integral and transport calculations
use the same signed carrier-balance solver. P8 (#87) replaces unchecked
`fsolve` calls on an absolute residual. A returned value must satisfy the
implemented density equation; an unsuccessful solve raises
`ChemicalPotentialError` rather than supplying a plausible finite number.

## Balance and existence

Energies, including μ, E_F and the band offset E_g, are in kelvin. At each
positive temperature T, solve in η = μ/T. The carrier density at T = 0,
computed from E_F by the existing `spb_carCon`, sets the conserved target.
No doping parameter or band convention is changed.

For SPB the equation is n(μ, m, T) = n(E_F, m, 0). A finite-temperature root
exists only when sign(m) E_F > 0. Mass must be finite and nonzero.

DPB keeps band 1 valence with edge 0, and band 2 with edge E_g and type
s = sign(r), where the low-level mass coordinate is r = R/N and the public
`m_eff` is R = m₂/|m₁|. Here N = N₂/N₁ > 0. The signed density mass is
r N^(5/3) = R N^(2/3), giving population weight N |R|^(3/2). The equation is

```text
-p(μ, T) + s n₂(μ - E_g, T) = -p(E_F, 0) + s n₂(E_F - E_g, 0).
```

For r > 0 the exact parabolic-band balance has a unique physical root,
including when the target is zero. For r < 0 both bands are valence;
a finite root exists only when E_F < max(0, E_g). Invalid domains are
rejected. For example, r = 1.01, E_g = 1000 K, E_F = 0 and N = 1
give a root close to the midpoint of the gap at 50 K.

### Admissible domains and their edges (P15)

The conserved target is the T = 0 density. Where it is zero for bands of
one carrier type, every finite μ gives a positive population at T > 0, so no
finite root exists. The edges belong to the no-root side.

| Model and bands                     | Finite root exists | No-root code                          |
| ----------------------------------- | ------------------ | ------------------------------------- |
| SPB, any nonzero m                  | sign(m) E_F > 0    | `chemical_potential_spb_fermi_energy` |
| DPB, r > 0 (valence and conduction) | always             | none                                  |
| DPB, r < 0 (two valence bands)      | E_F < max(0, E_g)  | `chemical_potential_dpb_fermi_energy` |
| SPB m = 0 or DPB r = 0              | never              | `chemical_potential_zero_mass`        |

Explicit DPB bands use their own codes, listed in the
[API README](../../../apps/api/README.md). `tests/test_no_root_domain.py` checks
each edge, points 1e-9 K inside it against an independent mpmath density, and
roots across the whole E_F range for r > 0. A Fermi energy inside a band but
so close to its edge that the T = 0 density underflows, such as 1e-300 K,
has a root analytically; it fails as a numerical `ChemicalPotentialError`,
not as a no-root domain. These domains follow from the implemented
parabolic-band balance; they still await physicist confirmation (#106).

## One band filled by μ at 300 K

SPB and SKB take the filling as either E_F, `fermi_energy`, or μ at 300 K, `mu_300_k`, never both
(`band_filling.py`). The API takes μ only and converts E_F of saved points
(`POST /api/fermi-energy/convert`). Both are energies in K from the band edge on the electron axis. μ(300 K) sets
the conserved density, which is the balance above solved the other way round. With s the sign of
the mass, η = sμ/(300 K) and ε = 300 K/E_K (0 for SPB), the mass cancels:

```text
s·E_F (1 + s·E_F/E_K) = 300 K · V(η, ε)^(2/3),   V = ∫₀^∞ (−∂f/∂x)[x(1 + εx)]^(3/2) dx
```

with V = (3/2) F_{1/2}(η) for SPB. The curves are those of that
E_F, through the same solver. Every finite μ gives a positive density, so a fit searches μ on a
linear scale on both sides of the edge, by default within ±2 eV, and needs no carrier branch for it;
the mass keeps its sign. Bounds of one sign that span over a decade are searched on a log scale.

Far outside the band the density is negligible (at sμ = −2 eV, E_F is about 1e-20 K), and S is only
the formal value of a single band. For SKB it stops being physical once sμ is below about −E_K/2:
the band across the gap, which the model leaves out, then holds more carriers. `verified-sequential-v2` does not fit μ(300 K).
The models describe E_F as their parameter; `band_filling.potential_description` gives the same
modes with μ(300 K).

## Two or three bands filled by μ at 300 K

TPB and Kane + parabolic take the same two fillings, both from the edge of band 1
(`band_composition.py`). μ(300 K) gives the conserved excess as the sum of the bands' carriers at
300 K, D = Σ sᵢ nᵢ(μ − Eᵢ, 300 K), with each band's carrier density at that temperature, and μ(T) then
solves the same balance. The curves are those of the E_F with the same D. Every E_F in an empty gap
means D = 0, so it does not show where μ lies there; each μ(300 K) has its own D.

D of light doping beside a small gap is the small difference of two larger carrier counts, so a
rounded μ(300 K) stands for a slightly different doping, and below about 100 K the sign of S can
then change. E_F keeps the digits of that doping.

Near n = p, bands of both types with a few electrons or a few holes can fit S almost equally well,
and S need not have the sign of the majority carriers: lighter minority carriers can outweigh them,
more so with a small gap and no low-temperature data. A fit in E_F rarely crosses between the types,
as the whole gap gives n = p. The nested search in μ(300 K) can (`composition_carrier_types.py`).
Where its result has the type that S does not show, or a fit with the other type came within the χ²
window, the search runs again with μ at each grid point held to the other type. A short fit of the
other type from the result can also call for it. That fit moves only the bands the search kept, and
is left out if neither these nor the band they are placed from is of the other type. It counts if its χ² of S comes within three window
widths and, where S does not favour it, that of all data too, or if it crosses n = p but shows the
result to be far from the best. Each fit counts for the type it ends on, and one clearly better than
another of its type, by the same two χ², replaces it. Places that only the short fit found are "not
determined".

The two types are compared as in explicit DPB: by χ² of S (and R_H), then, within the window, by χ²
of all data. If that ties too, every parameter that differs is "not determined", the other solution
is kept as an alternative and the message says so. The second search takes about as long as the
first. Past 120 s in all it is dropped, and the message says that, as it does if no fit of the other
type was found.

## A band offset that moves with temperature

Explicit DPB and Kane + parabolic bands take a held slope α of the band offset,
Δ(T) = E₂ − E₁ = Δ₃₀₀ + α·(T − 300 K). α > 0 raises band 2: a lower valence band 2 that rises towards
band 1 has α > 0. A gap that closes on heating has α < 0 with the conduction band as band 2, and α > 0
with the valence band as band 2.

The filling gives D at 300 K, D stays the same at every temperature, and μ(T) solves the balance with
the edges of that temperature. Each point of a curve is therefore the point of a constant offset Δ(T)
at the same D. S follows from the conductivity-weighted mean of E − μ(T), with the edges at T. Whether
the part of an edge's shift that comes from lattice vibrations adds to S is left open; it is not
included. The masses and E_K stay constant, although in PbTe and PbSe both grow with T.

Kane + parabolic bands with a slope take the filling as follows:

- A curve takes μ at 300 K, or D itself (`net_electron_density_per_m3`).
- A fit takes μ at 300 K, free or held, and refuses a given D. D is the same at every temperature of one
  trial set of parameters, but can differ between trial sets.
- A doping sweep sets D at each of its points and refuses a given one.
- E_F(0) is refused, and no μ(0 K) is reported: the linear law Δ(T) need not hold down to 0 K.

TPB takes no slope.

A fit never changes α, and its χ² hardly shows an error of 10⁻⁴ eV/K in it. This was tried on 150
synthetic pairs of valence bands with α of 1 to 5·10⁻⁴ eV/K, acoustic phonons and noise of 2 and 5 %,
with curves made by the Kane + parabolic model itself and E_K known. A fit of S and R_H counted as right
when it kept band 2 with Δ₃₀₀ within 0.05 eV and m₂/m₁ within a factor of 1.4. That held for 55 % of the
pairs with the true slope, 23 % with a slope wrong by 10⁻⁴ eV/K and 5 % with no slope. In 50 pairs with
α = 0, a needless slope of 10⁻⁴ eV/K lowered that share from 32 % to 10 %. Leave α at 0 unless a source
gives it, and check there which band is band 2, the sign, the temperature range and whether the quantity
is this difference of edges. The limit of ±0.002 eV/K only catches wrong units; it says nothing about a
material.

## μ at 0 K as a result

A fit whose input is not E_F reports `derived_mu_0_k` (`zero_kelvin_level.py`): the level that gives
its D at T → 0, which is the E_F of the same bands. Where D = 0 and a whole gap separates the bands
it is the middle of the gap, the limit of μ(T). A fit with a held slope of the band offset has none:
its bands at 0 K are not known.

## Numerical checks

The solver uses Brent's method on the signed normalized balance,
starting with a symmetric reduced-energy bracket spanning the temperature,
Fermi energy and band-offset scales, and expanding until signs differ.
Each unique temperature is solved independently. Temperatures are sorted
and deduplicated, then roots and diagnostics return in the caller's order.
All temperatures step together: `lane_roots.brentq_lanes` takes the steps of
`scipy.optimize.brentq` for each bracket in the same floating-point
operations, and `fermi_integrals.scaled_fermi_integrals` evaluates the
balance at every open temperature at once, so each root is the one a
`brentq` solve of that temperature alone finds, to the last bit. Where
several temperatures fail, the error of the lowest one is raised.
Changing temperature order or solving a point alone must change μ by no
more than 1e-9 K.

Normalize the signed residual by the larger of the total unsigned
finite-temperature density and the absolute conserved target. The scale
must be finite and positive. For a zero-target DPB balance with opposite
carrier signs, P14 evaluates the same dimensionless residual as
`tanh(log(n₂/p)/2)`, using scaled Fermi integrals so both populations can
be below the absolute density range. The solver uses the displacement from
the midpoint in units of T and certifies the final rounded μ. Other density
balances still require a normal binary64 scale. Accept a root only with
absolute normalized residual at most 1e-12. Bracketing failure, iteration
failure, nonfinite values or an excessive residual raise an explicit error.

A DPB balance with a nonzero target is solved as a shift from the band edge
nearest E_F: from 0 for band 1, or from E_g for band 2 (P34, #264). μ and
μ − E_g are each formed from that shift in one rounding, and the certificate
is the residual of exactly those two values. A few kelvin from a distant
edge, for example μ − E_g ≈ 2 K at E_g ≈ 5.7·10⁴ K and T ≈ 2.75 K, one float
of absolute μ moves the density by about 2·10⁻¹² relative, so for some
temperatures no absolute float meets 1e-12, while μ − E_g resolves the root to
about 1e-16. `ChemicalPotentialResult.band_2_offset_k` returns μ − E_g, and
`dpb_chemPot_vs_temp` returns an `EdgeReferencedPotential`: an array of
absolute μ that also carries it. Transport reads band 2's reduced energy
through `band_2_offset`, which uses the carried offset only for the gap it
was solved with. Arithmetic, indexing and copies give a plain absolute μ, so
a stale offset is never read. Explicit DPB does the same for its band 2
edge: when the first root is nearer that edge, it is solved again as a shift
from it, and transport reads each band's certified μ − edge. The tolerance
is unchanged. When even the edge coordinate cannot meet it, the error says
that no representable chemical potential meets the density tolerance.

When the opposite-sign bands have equal density-of-states normalization
and the target is zero, the representable midpoint is an exact root by
symmetry. The solver returns it directly. If the Hall weights also match,
the two Hall contributions cancel at that root.

`spb_chemPot_diagnostics` and `dpb_chemPot_diagnostics` return
`ChemicalPotentialResult`: `chemical_potential` in kelvin,
`normalized_residual` and per-temperature success `status`. Returned statuses
are always `converged`: failure diagnostics are carried by an exception, not
by a partial result array. An invalid point aborts with an error carrying `temperature`,
`reason` and, when available, `normalized_residual`; no partial array is
used for transport. The existing `*_chemPot_vs_temp` methods return only
the checked roots.

No-root domains use `NoFiniteChemicalPotentialError`, a subclass of
`ChemicalPotentialError`. A fit requires a valid initial evaluation. During
optimization only analytically invalid trial points are rejected; numerical
failures at admissible parameters remain fatal. The bounded two-point numerical
Jacobian reverses or shortens a stencil crossing a no-root boundary. Held
parameters use the same domain rules, including a fully held start. A valid
start extremely close to both a box bound and the coupled density-domain
boundary may be moved outside the domain by SciPy's initial inward adjustment.
That numerical initialization failure is reported explicitly; the wrapper
does not change coordinates, solver or bounds to force an interior point.

Invalid starts and numerical failures become fit status `failed` with a
fixed safe message. A start in a no-root domain gets a message naming that
domain. A calculation with an uncertifiable density root fails
the whole request with HTTP 422; there are no partial density-root arrays.
This is an intentional contract change from legacy 200/null responses.
Numeric values from exceptions are not copied into fit messages or logs.

## Limits and evidence

The normalized residual measures numerical carrier conservation within the
parabolic-band model. P14 uses the continuous Fermi-integral implementation
documented in [the golden results](golden-results.md#stable-fermi-integrals-p14).
The P8 version used a table and tail approximations for F₁/₂. Its historical
evidence is preserved below. For T = 2 K, E_g = 2833.6537 K, r = 0.25845,
E_F = 2192.647 K and N = 7.6606, the checked root is
μ ≈ 1413.766203766843 K, consistent with an independent Boltzmann limit.
A dimensional carrier density can round to zero even when its normalized
ratio is representable.

### Historical P8 validation

Previously observed new fit failures on the P8 solver-only version were optimizer
trial-domain exits after admissible starts, not proof that the data or model
had no solution. The domain-aware fit wrapper now distinguishes those trial
points from numerical failures. The updated fixture below records the actual
post-correction statuses: 354 curves, 33 converged fits and three failures
from the original invalid-bounds inputs. It must not be used as independent validation of
model applicability, identifiability or fit quality. Restoring the default
SciPy residual arithmetic and Jacobian storage layout changes some recorded
parameters and iteration counts on the already flagged collapsed-mass SiP
fits (#107). Their sensitivity to rounding remains a model/identifiability
limitation, not evidence of an improved fit.

Original desktop captures remain unchanged. `tests/fixtures/physics/p8.json`
records the new results and explicit failures for every historical call,
with hashes of the desktop sources. These are implementation-generated
regression expectations, not independent physics validation. Independent desktop compatibility checks, analytic limits, boundary,
conservation and temperature-order tests check separate aspects of the contract. Regenerate from the repository root:

```sh
PYTHONPATH=packages/seeband_core/src uv run python packages/seeband_core/scripts/capture_p8_results.py
```

Human physicist confirmation of the conventions and the #71 desktop/web
comparison remain separate outstanding gates. Agent review supplies neither.

## P8 timing comparison

On one arm64 Mac with macOS 26.6.2 and Python 3.13.18, the median of five
50-point Seebeck calls from 50 to 800 K changed from 5.45 to 7.00 ms for
SPB (m = 1, E_F = 300 K), and from 10.47 to 13.31 ms for DPB
(m_eff = 1.01, E_g = 1000 K, E_F = −100 K, N = 1). These illustrative
local timings include the new checks; they are not a performance guarantee.
The implementation does not trade conservation checks for a faster fit.
