"""Converts a historical DPB point to explicit density, through the core."""

from seeband_core.model_interface import REFERENCE_TEMPERATURE_K, BandConfiguration, ExplicitBands

from seeband_api.domains.migration.schemas import ConvertedDpbPoint, LegacyDpbPoint
from seeband_api.shared.errors import ApiError
from seeband_api.shared.request_logging import log_calculation_failure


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
