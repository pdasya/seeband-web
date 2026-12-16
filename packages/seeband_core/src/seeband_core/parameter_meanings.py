"""What the scattering parameters A, F, B/G/bᵢ and C/D/rᵢ mean, by model and scattering law.

The names follow the semiconductor textbooks (Askerov 1985, Fistul 1984, Ravich 1968), with the
thermoelectrics name (the transport coefficient σ_E0 of Kang & Snyder 2017) where one exists. Their
meaning depends on the law: A is the acoustic coefficient under acPh, the acoustic baseline under
acPhDis and the 300 K coefficient under ionized. So a mode's base parameters carry the text of its
default law, and each other law whose text differs gets an override that changes the meaning and
nothing else: names, units, ranges, bounds and roles stay as they are. The derivations and sources
are on the Conventions page.
"""

from dataclasses import replace

from seeband_core import grain_boundary
from seeband_core.model_interface import FitMode, ParameterSpec

# By (parameter, bulk law). A grain-boundary law takes the text of its bulk law.
_SPB = {
    ("A", "acPh"): (
        "acoustic-phonon conductivity coefficient, σ = A·F₀(η), independent of T; also known as "
        "the transport coefficient σ_E0"
    ),
    ("A", "acPhDis"): (
        "acoustic-phonon conductivity coefficient without disorder, σ = A·F₀(η)·T/(T + 300 K·C)"
    ),
    ("A", "ionized"): (
        "ionized-impurity conductivity coefficient at 300 K, σ = A·(T/300 K)³·F₂(η); equals "
        "3·σ_E0 at 300 K"
    ),
    ("F", "dis"): (
        "short-range-disorder conductivity coefficient per kelvin (F·T is the transport "
        "coefficient σ_E0): σ = F·T·F₀(η)"
    ),
    ("C", "acPhDis"): (
        "disorder-to-phonon scattering ratio at 300 K; both scatter equally at 300 K·C, and 0 is "
        "phonons only"
    ),
}

_WEIGHT_2 = "its conductivity weight is (N₂/N₁)·{symbol}/M₂, M₂ = |m₂/m₁|"
_DPB = {
    ("A", "acPh"): (
        "acoustic-phonon conductivity coefficient of band 1, σ₁ = A·F₀(η₁), independent of T; "
        "also known as the transport coefficient σ_E0"
    ),
    ("A", "acPhDis"): (
        "acoustic-phonon conductivity coefficient of band 1 without disorder, "
        "σ₁ = A·F₀(η₁)·T/(T + 300 K·C)"
    ),
    ("A", "ionized"): (
        "ionized-impurity conductivity coefficient of band 1 at 300 K, "
        "σ₁ = A·(T/300 K)³·F₂(η₁); equals 3·σ_E0 at 300 K"
    ),
    ("F", "dis"): (
        "short-range-disorder conductivity coefficient of band 1 per kelvin (F·T is the "
        "transport coefficient σ_E0): σ₁ = F·T·F₀(η₁)"
    ),
    ("B", "acPh"): "relative scattering factor of band 2 (larger is weaker scattering): "
    + _WEIGHT_2.format(symbol="B"),
    ("B", "acPhDis"): (
        "relative acoustic scattering factor of band 2 (larger is weaker scattering): "
        + _WEIGHT_2.format(symbol="B")
        + ", times (T + 300 K·C)/(T + 300 K·D)"
    ),
    ("B", "ionized"): (
        "relative scattering factor of band 2 (larger is weaker scattering): "
        + _WEIGHT_2.format(symbol="B")
        + "; B = M₂² for identical impurities and isotropic valleys"
    ),
    ("G", "dis"): "relative scattering factor of band 2 (larger is weaker scattering): "
    + _WEIGHT_2.format(symbol="G"),
    ("C", "acPhDis"): (
        "disorder-to-phonon scattering ratio of band 1 at 300 K; both scatter equally at "
        "300 K·C, and 0 is phonons only"
    ),
    ("D", "acPhDis"): (
        "disorder-to-phonon scattering ratio of band 2 at 300 K; both scatter equally at "
        "300 K·D, and 0 is phonons only"
    ),
}

_SUBSCRIPTS = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


def _tpb() -> dict[tuple[str, str], str]:
    table = {
        ("A", law): text.replace("300 K·C", "300 K·r₁")
        for (name, law), text in _DPB.items()
        if name == "A"
    }
    table[("F", "dis")] = _DPB[("F", "dis")]
    for band in ("2", "3"):
        i = band.translate(_SUBSCRIPTS)
        weight = f"its conductivity weight is (N{i}/N₁)·b{i}/M{i}, M{i} = m{i}/m₁"
        table[(f"b{band}.weight", "acPh")] = (
            f"relative scattering factor of band {band} (larger is weaker scattering): {weight}"
        )
        table[(f"b{band}.weight", "dis")] = table[(f"b{band}.weight", "acPh")]
        table[(f"b{band}.weight", "acPhDis")] = (
            f"relative acoustic scattering factor of band {band} (larger is weaker scattering): "
            f"{weight}, "
            f"times (T + 300 K·r₁)/(T + 300 K·r{i})"
        )
        table[(f"b{band}.weight", "ionized")] = (
            f"relative scattering factor of band {band} (larger is weaker scattering): {weight}; "
            f"b{i} = M{i}² for identical impurities and isotropic valleys"
        )
    for band in ("1", "2", "3"):
        i = band.translate(_SUBSCRIPTS)
        table[(f"b{band}.crossover_ratio", "acPhDis")] = (
            f"disorder-to-phonon scattering ratio of band {band} at 300 K; both scatter equally "
            f"at 300 K·r{i}, and 0 is phonons only. Not the energy exponent r of τ ∝ εʳ"
        )
    return {key: text[0].upper() + text[1:] for key, text in table.items()}


TABLES: dict[str, dict[tuple[str, str], str]] = {"spb": _SPB, "dpb": _DPB, "tpb": _tpb()}

# The Kane models support acoustic phonons alone, so their texts need no override.
KANE_A = (
    "acoustic-phonon conductivity coefficient, σ = 3A·J₀(η, k_B·T/E_K); A·F₀(η) in the parabolic "
    "limit, where A is the transport coefficient σ_E0"
)
KANE_PARABOLIC_A = (
    "Acoustic-phonon conductivity coefficient of band 1: σ₁ = A·F₀(η₁) for a parabolic band 1, "
    "3A·J₀ for a Kane band 1"
)
KANE_PARABOLIC_WEIGHT = (
    "Empirical relative scattering factor b₂ of band 2, constant in T; its microscopic meaning "
    "is not established for a Kane band"
)


_BULK = "; bulk σ, without grain boundaries"


def _text(table: dict[tuple[str, str], str], name: str, law: str | None) -> str | None:
    """The text of the bulk law, which a grain-boundary law marks as the bulk part."""
    text = table.get((name, grain_boundary.base_scattering(law) or ""))
    if text is None or not grain_boundary.has_grain_boundary(law) or "σ" not in text:
        return text
    return text + _BULK


def with_meanings(mode: FitMode, model: str) -> FitMode:
    """The mode with the scattering texts of `model` (a key of TABLES), by law.

    Only meanings change. An override that a law already has keeps its numbers and takes the text,
    and a law whose text differs from the base text gets a copy of the base parameter with it.
    """
    table = TABLES[model]
    default = mode.default_scattering

    def base(spec: ParameterSpec) -> ParameterSpec:
        applies = default and (not spec.scattering or default in spec.scattering)
        laws = (default,) if applies else ()
        for law in laws + spec.scattering:
            text = _text(table, spec.name, law)
            if text is not None:
                return replace(spec, meaning=text)
        return spec

    parameters = tuple(base(spec) for spec in mode.parameters)
    overrides = []
    by_law: dict[str, tuple[ParameterSpec, ...]] = {}
    for law, specs in mode.parameter_overrides:
        by_law[law] = by_law.get(law, ()) + specs
    for law in dict.fromkeys(tuple(by_law) + mode.scattering):
        own = {spec.name: base(spec) for spec in by_law.get(law, ())}
        effective = {spec.name: spec for spec in parameters} | own
        for name, spec in effective.items():
            if spec.scattering and law not in spec.scattering:
                continue
            text = _text(table, name, law)
            if text is not None and text != spec.meaning:
                own[name] = replace(spec, meaning=text)
        if own:
            overrides.append((law, tuple(own.values())))
    return replace(mode, parameters=parameters, parameter_overrides=tuple(overrides))
