"""Physical constants of the core, from one set: CODATA 2022 (P20, #177).

k_B, e and h are exact in the 2019 SI; m_e is the CODATA 2022 value.
"""

import math

BOLTZMANN_J_PER_K = 1.380649e-23
ELEMENTARY_CHARGE_C = 1.602176634e-19
PLANCK_J_S = 6.62607015e-34
REDUCED_PLANCK_J_S = PLANCK_J_S / (2 * math.pi)
ELECTRON_MASS_KG = 9.1093837139e-31
BOLTZMANN_EV_PER_K = BOLTZMANN_J_PER_K / ELEMENTARY_CHARGE_C
