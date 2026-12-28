"""Synthetic data for the neural start of SeeBand fits (phase 0: explicit DPB).

Research tooling, outside the app: it calls `seeband_core` exactly as a fit evaluates explicit
DPB, and never changes it. The plan is `neural-start-plan-v3.md` (v3.1) in the project files.
"""

GENERATOR_VERSION = "0.2.0"
# KPB and TPB (`composition_gen`). 0.3.0: S in the structure's own mode. 0.4.0:
# no window that lost its ρ, ionized weights inside the bounds without clipping, no exactly
# compensated structure whose grain boundary sits on the side rounding chose.
COMPOSITION_VERSION = "0.4.0"


def generator_version(model: str) -> str:
    return GENERATOR_VERSION if model == "dpb" else COMPOSITION_VERSION
