/** Text that every layer shows: the app's name, statuses, quantities and units. */
export const SHARED_STRINGS = {
  appName: "SeeBand",
  /** The app's header and every page of the site show it. */
  feedbackButton: "Feedback",
  data: {
    units: {
      K: "K",
      C: "°C",
      "V/K": "V/K",
      "uV/K": "µV/K",
      "mV/K": "mV/K",
      "Ohm*m": "Ω·m",
      "Ohm*cm": "Ω·cm",
      "mOhm*cm": "mΩ·cm",
      "uOhm*m": "µΩ·m",
      "uOhm*cm": "µΩ·cm",
      "S/m": "S/m",
      "S/cm": "S/cm",
      "m^3/C": "m³/C",
      "cm^3/C": "cm³/C",
    },
    quantities: {
      seebeck: { symbol: "S", title: "Seebeck coefficient", unit: "V/K" },
      resistivity: { symbol: "ρ", title: "Resistivity", unit: "Ω·m" },
      conductivity: { symbol: "σ", title: "Conductivity", unit: "S/m" },
      hall: { symbol: "R_H", title: "Hall coefficient", unit: "m³/C" },
    },
  },
  status: {
    running: "Fitting…",
    settled: "Numerically settled",
    settledAtBound: "Settled at a bound",
    stalled: "Numerical fit stalled",
    notDetermined: "Parameters not uniquely determined",
    iterationLimit: "Iteration limit reached",
    budgetReached: "Time budget reached",
    stopped: "Stopped",
    failed: "Failed",
    suggested: "Initial guess",
  },
} as const;
