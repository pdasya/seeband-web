"""Converts a historical DPB point to explicit density, and E_F to μ(300 K), through the core."""

from seeband_core.band_filling import (
    FERMI_ENERGY,
    ONE_BAND_MODELS,
    POTENTIAL,
    potential_at_fermi_energy,
)
from seeband_core.fermi_energy_conversion import (
    composition_potential,
    explicit_potential,
    potential_bounds,
    potential_per_fermi_energy,
)
from seeband_core.model_interface import (
    REFERENCE_TEMPERATURE_K,
    BandConfiguration,
    Bounds,
    ExplicitBands,
)

from seeband_api.domains.migration.schemas import (
    ConvertedDpbPoint,
    ConvertedFermiEnergy,
    FermiEnergyPoint,
    LegacyDpbPoint,
)
from seeband_api.shared.errors import ApiError, ErrorDetail
from seeband_api.shared.request_checks import (
    KANE_MODEL,
    check_degeneracy,
    check_parameter_names,
    find_mode,
    invalid,
)
from seeband_api.shared.request_logging import log_calculation_failure
from seeband_api.shared.schemas import BoundsResponse

_INVALID = ("invalid_conversion", "Invalid conversion")
# RuntimeError is a root search without convergence, at energies far past any band.
_NO_CONVERSION = (ValueError, ArithmeticError, RuntimeError)


def convert_legacy_point(body: LegacyDpbPoint) -> ConvertedDpbPoint:
    from seeband_core.explicit_transport import potential_at_density, zero_temperature_density

    p = body.parameters
    if not {"m_eff", "fermi_energy", "band_gap"} <= p.keys() or p.get("m_eff") == 0:
        raise ApiError(
            422, "invalid_legacy_bands", "Supply nonzero m_eff, band_gap and fermi_energy"
        )
    if p.keys() - {"m_eff", "fermi_energy", "band_gap", "m1", "A", "B", "F", "G", "C", "D"}:
        raise ApiError(422, "invalid_legacy_bands", "Unknown legacy parameter")
    config: BandConfiguration = "vb_cb" if p["m_eff"] > 0 else "vb_vb"
    transport_names = ("A", "B", "C", "D", "F", "G")
    values = {name: p[name] for name in transport_names if name in p}
    values.update(mass_ratio=abs(p["m_eff"]), band_offset_k=p["band_gap"], m1=body.m1)
    try:
        density = zero_temperature_density(
            config, values, p["fermi_energy"], body.band_1_degeneracy, body.band_2_degeneracy
        )
        ExplicitBands(config, density)
        mu_300_k = potential_at_density(
            config,
            values,
            density,
            REFERENCE_TEMPERATURE_K,
            body.band_1_degeneracy,
            body.band_2_degeneracy,
        )
    except (ValueError, ArithmeticError) as exc:
        # The core's text can quote the values sent, so only its type goes to the log.
        log_calculation_failure(type(exc).__name__)
        raise ApiError(
            422, "invalid_legacy_bands", "These bands have no explicit density to convert to"
        ) from exc
    return ConvertedDpbPoint(
        band_configuration=config,
        net_electron_density_per_m3=density,
        parameters=values,
        mu_300_k=mu_300_k,
    )


def _filling_details(body: FermiEnergyPoint) -> list[ErrorDetail]:
    if FERMI_ENERGY in body.parameters and POTENTIAL not in body.parameters:
        return []
    return [invalid("not_a_fermi_energy_point", "Send a point filled by E_F", ["parameters"])]


def _held_details(body: FermiEnergyPoint) -> list[ErrorDetail]:
    return [
        invalid("unknown_parameter", "The point has no such parameter", ["held", name])
        for name in body.held
        if name not in body.parameters
    ]


def _bounds_of_potential(
    body: FermiEnergyPoint, band_mass: float, kane_gap_ev: float | None
) -> BoundsResponse | None:
    if body.bounds is None:
        return None
    try:
        found = potential_bounds(
            Bounds(body.bounds.lower, body.bounds.upper), band_mass, kane_gap_ev
        )
    except _NO_CONVERSION as exc:
        # A bound far past any band must not cost the point its value.
        log_calculation_failure(type(exc).__name__)
        return None
    return None if found is None else BoundsResponse(lower=found.lower, upper=found.upper)


def _one_band(body: FermiEnergyPoint) -> ConvertedFermiEnergy:
    kane = body.model == KANE_MODEL
    band = body.parameters["band_mass"], body.parameters["kane_gap_ev"] if kane else None
    mu_300_k = potential_at_fermi_energy(body.parameters[FERMI_ENERGY], *band)
    if kane and "kane_gap_ev" not in body.held:
        return ConvertedFermiEnergy(mu_300_k=mu_300_k)
    return ConvertedFermiEnergy(
        mu_300_k=mu_300_k,
        mu_300_k_per_fermi_energy=potential_per_fermi_energy(mu_300_k, *band),
        bounds=_bounds_of_potential(body, *band),
    )


def _converted(body: FermiEnergyPoint) -> ConvertedFermiEnergy:
    if body.model in ONE_BAND_MODELS:
        return _one_band(body)
    explicit = body.explicit_settings()
    if explicit is None:
        structure = body.band_structure()
        mu_300_k = composition_potential(body.fit_mode, structure, body.parameters)
    else:
        mu_300_k = explicit_potential(
            explicit, body.parameters, body.band_1_degeneracy, body.band_2_degeneracy
        )
    return ConvertedFermiEnergy(mu_300_k=mu_300_k)


def convert_fermi_energy(body: FermiEnergyPoint) -> ConvertedFermiEnergy:
    if body.model == "dpb" and body.parameterization != "explicit_fermi_v1":
        detail = invalid(
            "not_a_fermi_energy_point",
            "DPB converts from explicit_fermi_v1; POST /api/dpb/migrate takes historical points",
            ["parameterization"],
        )
        raise ApiError(422, *_INVALID, [detail])
    _, fit_mode = find_mode(body, body.fit_mode, *_INVALID)
    details = [
        *_filling_details(body),
        *_held_details(body),
        *check_degeneracy(body.band_1_degeneracy, body.band_2_degeneracy, fit_mode),
        *check_parameter_names(list(body.parameters), "parameters", fit_mode),
    ]
    if details:
        raise ApiError(422, *_INVALID, details)
    try:
        return _converted(body)
    except _NO_CONVERSION as exc:
        # The core's text can quote the values sent, so only its type goes to the log.
        log_calculation_failure(type(exc).__name__)
        code = getattr(exc, "code", None)
        raise ApiError(
            422,
            "no_chemical_potential",
            "These bands hold no carriers at this Fermi energy, or lie outside the model",
            [] if code is None else [invalid(code, "No carriers to convert", ["parameters"])],
        ) from exc
