# Curve availability

Core 0.3.0 offers acPh, dis and ionized in every SPB/DPB fit mode, including
S-only. The availability matrix is unchanged; coefficients requiring a
conductivity amplitude still need resistivity data. See [ionized transport](ionized-impurities.md).

Which curves each mode offers through `POST /api/calc`, from the desktop's additional graphs windows. Availability does not depend on scattering, except that the mobilities take only acPh, dis and acPhDis (footnote 1). SPB S + ρ + R_H and its curves are enabled after the [P4/P12 correction](spb-hall-fit.md).

| Kind                              | SPB S               | SPB S + ρ, S + ρ + R_H | DPB S                | DPB S + ρ            | DPB S + ρ + R_H |
| --------------------------------- | ------------------- | ---------------------- | -------------------- | -------------------- | --------------- |
| `measured`                        | yes                 | yes                    | yes                  | yes                  | yes             |
| `seebeck`                         | `same_as_measured`  | `same_as_measured`     | `same_as_measured`   | yes                  | yes             |
| `seebeck_by_band`                 | `single_band`       | `single_band`          | yes                  | yes                  | yes             |
| `chemical_potential`              | yes                 | yes                    | yes                  | yes                  | yes             |
| `electrical_conductivity`         | `needs_resistivity` | yes                    | `needs_resistivity`  | yes                  | yes             |
| `electrical_conductivity_by_band` | `single_band`       | `single_band`          | `needs_resistivity`  | yes                  | yes             |
| `thermal_conductivity`            | `needs_resistivity` | yes                    | `needs_resistivity`  | yes                  | yes             |
| `carrier_concentration_by_band`   | `not_on_desktop`    | `not_on_desktop`       | yes, at the given m1 | yes, at the given m1 | yes, absolute   |
| `power_factor`                    | `needs_resistivity` | yes                    | `needs_resistivity`  | yes                  | yes             |
| `hall_mobility`                   | `needs_hall`        | S + ρ + R_H only¹      | `needs_hall`         | `needs_hall`         | yes¹            |
| `weighted_mobility`               | `needs_resistivity` | yes¹                   | `needs_resistivity`  | yes¹ ²               | yes¹ ²          |

¹ For acPh, dis and acPhDis only: these laws share τ ∝ ε^(-1/2), so σ_E0 and Matthiessen's split hold exactly. Under ionized impurities or grain boundaries the calculation fails with `calculation_failed`.
² With explicit band types, the only ones the API calculates. The core's legacy DPB answers `needs_band_types`, a choice of scope.

The last three are not on the desktop. `power_factor` is S²σ; `hall_mobility` is μ_H = σ|R_H| with each band's drift mobility σᵢ/(e|nᵢ|); `weighted_mobility` is each parabolic band's μ_w = σ_E0/[8πe(2mₑk_BT)^(3/2)/(3h³)] (Snyder et al. 2020) and Snyder's eq 1 from the model's S and ρ. TPB and Kane + parabolic offer the same kinds with the same rules; SKB offers `power_factor` and `hall_mobility` and answers `kane_band` for `weighted_mobility`. See `derived_curves.py`.

`thermal_conductivity` is the electronic part only, κ_e, with the bipolar term in DPB. There is no lattice term, on the desktop or here.

`seebeck` is a separate call on the desktop in DPB S + ρ and S + ρ + R_H, where it gives exactly the S of `measured`, in every run compared here. `same_as_measured` marks the modes with no such call.

## Relative and absolute n

Carrier concentration scales with m1^1.5, where m1 is the mass of band 1, and only R_H can set it. The core's legacy DPB S and S + ρ use m1 = 1, as on the desktop, so their n is **relative**: its size rests on that assumption.

In DPB S + ρ + R_H, n uses the m1 it is given, and the mode reports it as **absolute**. That describes the mode, not the value: at the default m1 = 1, before a fit, n equals the relative one.

P2 (#81) corrects the DPB Hall prefactor. At fixed R_H and unchanged band/scattering parameters, the inferred m₁ increases by 2^(2/3) and its carrier density doubles, unless bounds limit the fit.

With explicit band types every mode takes m1 and is flagged absolute: n is that of the m1 given. In S
and S + ρ no data determine m1, so there the size of n still rests on that assumption.

## The sign of n

Band 1 is a valence band, so its reported n is negative. Band 2 takes the sign of `m_eff`, so with `m_eff` below 0 both reported densities are negative. These signed outputs are distinct from nonnegative carrier populations; a physicist should confirm the reporting convention.

The earlier desktop prefactor gave |R_H n e| = 0.50 in the degenerate single-band limit. P2 (#81) corrects this magnitude to 1. Away from that limit, the Hall factor is not generally 1. P13 (#104) corrects longitudinal negative-band weights; Hall keeps carrier signs and uses the corrected resistivity. See [positive DPB weights](dpb-positive-weights.md).

m1 below 0 gives complex values, which the API refuses with `calculation_failed`. m1 = 0 gives an n of 0.

## Known errors in these curves

P3 (#82) makes acPhDis conductivity, thermal conductivity and band contributions use the same 300 K scattering-parameter scale as resistivity. σρ = 1 and band conductivities add to total σ. P11 (#102) also makes the summed weighted Seebeck contributions agree with total S on multi-point grids by applying each temperature's weight separately.

## Differences from the desktop

- **One button, two kinds.** The desktop's Seebeck coefficient and Electrical conductivity buttons in DPB draw each band and the total together. Here those are separate kinds. In DPB S, the total is `measured`.
- **Unit of n.** The desktop multiplies n by 1e6 for its graph, which gives m⁻³. Curves here keep the core's cm⁻³, as their names say.
- **Values after a fit.** The desktop's buttons read the sliders, not the fit. Until "Adjust to fit" is pressed, a graph uses the old values, and after it they are cut to slider steps. Here a curve uses the exact values it is given. So in every scattering type, a curve at fitted values can differ from the desktop's graph.
- **Scale of C and D (D20).** At one slider position, with `acPhDis`, the desktop's buttons use C and D 100 times apart from a fit's start. Here a curve uses core units. V1 records it.
- **Grid.** The desktop always uses 50 points. Here `points` is a choice, with 50 as the default.
- **Print to file** on the desktop is export, which belongs to R4, including the extra row at T = 0 in its chemical potential file.
