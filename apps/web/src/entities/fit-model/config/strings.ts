export const FIT_MODEL_STRINGS = {
  explicitDpb: {
    unoccupiedBands:
      "For VB + VB, set E_F below the higher valence-band edge. For CB + CB, set E_F above the lower conduction-band edge.",
    carrierMismatch:
      "The chosen E_F gives the opposite carrier excess to the session's carrier type. Adjust E_F.",
    potentialUnoccupiedBands:
      "The chosen μ leaves the bands without carriers at 300 K. Set it nearer to a band edge.",
    potentialCarrierMismatch:
      "The chosen μ gives the opposite carrier excess to the session's carrier type. Adjust μ.",
    fermiRepresentation: "Explicit bands · Fermi energy",
    carrierType: "Carrier type",
    fermiHint:
      "Set E_F relative to Band 1 in Parameters. For VB + CB, E_F may lie inside the band gap.",
    levelIdentity: (
      parameterization: string,
      configuration: string,
      carrier?: string,
    ) =>
      `Parameterization: ${parameterization}; configuration: ${configuration}${carrier === undefined ? "" : `; carrier type: ${carrier}`}`,
    slopeSymbol: "dΔ/dT",
    slopeMeaning:
      "Temperature slope of the band offset: Δ(T) = Δ + dΔ/dT · (T − 300 K); never fitted",
    slopeIdentity: (slope: string) =>
      `Band offset: Δ(T) = Δ + dΔ/dT · (T − 300 K); dΔ/dT = ${slope} eV/K, not fitted`,
    // As written in exported files, in plain ASCII.
    slopeUnitPlain: "eV/K",
    slopeUnit: "× 10⁻⁴ eV/K",
    slopeLabel: "dΔ/dT, 10⁻⁴ eV/K",
    slopeHint:
      "Change of Δ with temperature; set by you, never fitted; above 0 when E₂ − E₁ grows on heating; in 10⁻⁴ eV/K",
    slopeInvalid: (limit: string) =>
      `Enter a number from −${limit} to ${limit}. The last valid value stays in use.`,

    archivedDensity: "Archived fixed-density session",
    representationLabel: "Representation",
    densityMeaning: "Signed net electron density n − p",
    densitySymbol: "n − p",
    // As written in exported files, in plain ASCII.
    densityUnit: "m^-3",
    configuration: "Band configuration",
    bandLabel: (band: number, kind: string) => `Band ${band} (${kind})`,
    configurations: { vb_vb: "VB + VB", vb_cb: "VB + CB", cb_cb: "CB + CB" },
    density: "Net electron density n − p (m⁻³)",
    densityRequired:
      "The saved carrier balance is incompatible with the band configuration.",
    migrationTitle: "Convert historical DPB session",
    migrationHint:
      "Confirm the positive single-valley mass and both valley multiplicities, excluding spin. Saved multiplicities may have been defaults. Original inputs and fit results are preserved; new fits use fresh bounds.",
    mass: "Single-valley |m₁| (mₑ)",
    hallMassConvention: "Saved Hall mass convention",
    chooseHallMassConvention: "Choose the saved mass convention",
    singleValleyMass: "Single-valley mass",
    allValleyMass: "All-valley density-of-states mass",
    savedHallMass: (mass: string, multiplicity: string) =>
      `Saved Hall |m₁|: ${mass} mₑ; saved N₁: ${multiplicity}.`,
    hallMassHint:
      "Confirm the convention used when this mass was saved. Core version 0.3.0 alone does not identify it. An all-valley mass is divided by the saved N₁^(2/3); the single-valley value used for conversion is shown below. This converts the saved point and does not guarantee reproduction of older Hall curves.",
    confirm: "Confirm scale and convert",
    cancel: "Cancel",
    migrationFailed:
      "Conversion failed. Check the legacy mass ratio and absolute scale, then retry.",
    legacyResult:
      "Original historical session and fit (legacy parameterization)",
    identity: (configuration: string, density: number) =>
      `Parameterization: explicit_density_v1; configuration: ${configuration}; net electron density: ${density} m⁻³`,
  },
  parameters: {
    title: "Parameters",
    fixed: "not fitted",
    held: "held",
    hold: (symbol: string) => `Hold ${symbol} at its value in a fit`,
    eligibleToFit:
      "Eligible to fit: a fit may move it. Lock it to keep its value.",
    heldByYou: "Held: a fit keeps this value. Unlock it to let a fit move it.",
    setByMode: (symbol: string) => `${symbol}: set manually in this mode`,
    setByModeHint:
      "Set manually in this mode: this fit mode does not fit it and uses the value you set. Where it still enters the model, the result depends on that value. A mode with more data may fit it.",
    about: (symbol: string) => `About ${symbol}`,
    symbols: {
      band_mass: "m",
      mass_ratio: "m₂/m₁",
      band_offset_k: "Δ",
      m_eff: "m₂/m₁",
      band_gap: "E_g",
      fermi_energy: "E_F",
      mu_300_k: "μ",
      kane_gap_ev: "E_K",
      m1: "m₁",
      // Three bands: edges, masses and weights relative to band 1.
      "b2.edge_offset_k": "E₂ − E₁",
      "b3.edge_offset_k": "E₃ − E₁",
      "b1.mass_me": "m₁",
      "b2.mass_ratio": "m₂/m₁",
      "b3.mass_ratio": "m₃/m₁",
      "b2.weight": "b₂",
      "b3.weight": "b₃",
      "b1.crossover_ratio": "r₁",
      "b2.crossover_ratio": "r₂",
      "b3.crossover_ratio": "r₃",
      // Grain boundaries: G_GB apart from the DPB disorder ratio G.
      gb_ratio: "G_GB",
      gb_barrier_k: "E_b",
    },
    labels: {
      band_mass: "m*/mₑ",
    } as Record<string, string>,
    // Short hover texts: name; also known as …; unit. The formulas stay on the Conventions page.
    hints: {
      byModel: {
        spb: {
          fermi_energy:
            "Fermi energy at T = 0 from the band edge; also known as the chemical potential at T = 0; in eV",
        },
        skb: {
          fermi_energy:
            "Fermi energy at T = 0 from the band edge; also known as the chemical potential at T = 0; in eV",
          A: "Acoustic-phonon conductivity coefficient; also known as the transport coefficient σ_E0 (parabolic limit); in S/m",
        },
        kpb: {
          A: "Acoustic-phonon conductivity coefficient of band 1; also known as the transport coefficient σ_E0 (parabolic limit); in S/m",
          "b2.weight":
            "Relative scattering factor of band 2; empirical, constant in T",
        },
      } as Record<string, Record<string, string>>,
      byLaw: {
        A: {
          acPh: "Acoustic-phonon conductivity coefficient; also known as the transport coefficient σ_E0; in S/m",
          acPhDis:
            "Acoustic-phonon conductivity coefficient without disorder; also known as the transport coefficient σ_E0; in S/m",
          ionized:
            "Ionized-impurity conductivity coefficient at 300 K; also known as 3·σ_E0, the transport coefficient; in S/m",
        },
        F: {
          dis: "Disorder (alloy) conductivity coefficient per kelvin; F·T is the transport coefficient σ_E0; in S/(m·K)",
        },
        B: {
          acPh: "Relative scattering factor of band 2; larger is weaker scattering; 1 = same deformation potential as band 1",
          acPhDis:
            "Relative scattering factor of band 2; larger is weaker scattering; 1 = same deformation potential as band 1",
          ionized:
            "Relative scattering factor of band 2; larger is weaker scattering; ≈ (m₂/m₁)² for the same impurities",
        },
        G: {
          dis: "Relative scattering factor of band 2; larger is weaker scattering; 1 = same disorder strength as band 1",
        },
        "b2.weight": {
          acPh: "Relative scattering factor of band 2; larger is weaker scattering; 1 = same deformation potential as band 1",
          acPhDis:
            "Relative scattering factor of band 2; larger is weaker scattering; 1 = same deformation potential as band 1",
          dis: "Relative scattering factor of band 2; larger is weaker scattering; 1 = same disorder strength as band 1",
          ionized:
            "Relative scattering factor of band 2; larger is weaker scattering; ≈ (m₂/m₁)² for the same impurities",
        },
        "b3.weight": {
          acPh: "Relative scattering factor of band 3; larger is weaker scattering; 1 = same deformation potential as band 1",
          acPhDis:
            "Relative scattering factor of band 3; larger is weaker scattering; 1 = same deformation potential as band 1",
          dis: "Relative scattering factor of band 3; larger is weaker scattering; 1 = same disorder strength as band 1",
          ionized:
            "Relative scattering factor of band 3; larger is weaker scattering; ≈ (m₃/m₁)² for the same impurities",
        },
      } as Record<string, Record<string, string>>,
      byName: {
        band_mass:
          "Band-edge density-of-states effective mass; sign sets the band: + conduction, − valence; its size matters only with R_H; in mₑ",
        m1: "Single-valley effective mass of band 1; also known as the band mass m_b*; DOS mass = N₁^(2/3)·m₁; in mₑ",
        "b1.mass_me":
          "Single-valley effective mass of band 1; also known as the band mass m_b*; DOS mass = N₁^(2/3)·m₁; in mₑ",
        m_eff:
          "Single-valley mass ratio of band 2 to band 1; sign sets the type of band 2",
        mass_ratio: "Single-valley mass ratio of band 2 to band 1",
        "b2.mass_ratio": "Single-valley mass ratio of band 2 to band 1",
        "b3.mass_ratio": "Single-valley mass ratio of band 3 to band 1",
        band_gap:
          "Edge of band 2 from band 1; also known as the band gap (VB + CB) or the band offset ΔE (same type); in eV",
        band_offset_k:
          "Edge of band 2 from band 1; also known as the band offset Δ, or the band gap for VB + CB; the value at 300 K; in eV",
        "b2.edge_offset_k":
          "Edge of band 2 from band 1; also known as the band offset ΔE, or the band gap for VB + CB; in eV",
        "b3.edge_offset_k":
          "Edge of band 3 from band 1; also known as the band offset ΔE, or the band gap for VB + CB; in eV",
        fermi_energy:
          "Fermi energy at T = 0 from the edge of band 1; also known as the chemical potential at T = 0; in eV",
        mu_300_k:
          "Chemical potential from the edge of band 1; the value at 300 K; also known as the Fermi level; in eV",
        kane_gap_ev:
          "Kane gap, sets the non-parabolicity; also known as the direct gap of the two-band Kane model; in eV; held by default",
        C: "Disorder-to-phonon scattering ratio of band 1 at 300 K; crossover at 300 K·C; 0 = phonons only",
        D: "Disorder-to-phonon scattering ratio of band 2 at 300 K; crossover at 300 K·D; 0 = phonons only",
        "b1.crossover_ratio":
          "Disorder-to-phonon scattering ratio of band 1 at 300 K; crossover at 300 K·r₁; 0 = phonons only (not the exponent r of τ ∝ εʳ)",
        "b2.crossover_ratio":
          "Disorder-to-phonon scattering ratio of band 2 at 300 K; crossover at 300 K·r₂; 0 = phonons only (not the exponent r of τ ∝ εʳ)",
        "b3.crossover_ratio":
          "Disorder-to-phonon scattering ratio of band 3 at 300 K; crossover at 300 K·r₃; 0 = phonons only (not the exponent r of τ ∝ εʳ)",
        gb_ratio:
          "Grain-boundary ratio μ₀/μ_GB of band 1 at 300 K (Seto model)",
        gb_barrier_k: "Grain-boundary barrier height (Seto model); in eV",
      } as Record<string, string>,
      // Added under a grain-boundary law to a text that sets the size of σ.
      bulk: "; bulk, without grain boundaries",
    },
    // The band that the sign of the SPB mass selects.
    bandType: {
      conduction: "CB",
      valence: "VB",
      conductionName: "Conduction band",
      valenceName: "Valence band",
    },
    units: {
      m_e: "in mₑ",
      K: "in K",
      eV: "in eV",
      dimensionless: "",
      unknown: "unit not known",
      "S/(m K)": "S/(m·K)",
    },
    editBounds: "Edit bounds",
    boundsTitle: "Bounds of the fit",
    boundsDone: "Done",
    closeBounds: "Close",
    defaultBounds: "Default bounds",
    explorationBounds: "Wide exploration bounds",
    explorationHint:
      "Wide exploration bounds are numerical allowances for a first look: band-edge separation ±5 eV, E_F or μ ±8 eV, masses 0,005 to 100 mₑ on the sign of their start, |m₂/m₁| 0,001 to 1000, A 0,1 to 10⁷ S/m, F 3·10⁻⁴ to 10⁵ S/(m·K), B and G 10⁻⁴ to 10⁴. They say nothing of your sample: whether a parabolic band applies, which bounds suit it and how many valleys it has stay your judgment. Far from the defaults, deep Fermi-integral tails and the chemical-potential solve can fail or be unreliable. Start values, holds and N₁, N₂ stay as they are, and Default bounds restores the defaults.",
    boundsHint:
      "What a fit of this mode may reach. Values do not move with them, and each slider follows.",
    boundLowerTitle: "Lower",
    boundUpperTitle: "Upper",
    boundLower: (symbol: string) => `${symbol}, lower bound`,
    boundUpper: (symbol: string) => `${symbol}, upper bound`,
    boundsInvalid:
      "The lower bound must be below the upper. The last valid bounds stay in use.",
    outOfRange: (minimum: string, maximum: string) =>
      `enter a number from ${minimum} to ${maximum}. The last valid value stays in use.`,
  },
  composition: {
    hint: "Three parabolic bands. Choose each band's type and its valley count; edges, masses and weights are parameters.",
    band: (band: number) => `Band ${String(band)}`,
    types: { vb: "VB", cb: "CB" },
    valleysHint:
      "Valley counts Nᵢ exclude spin, are positive integers and are not fitted.",
    valleysInvalid:
      "Each Nᵢ must be a positive integer. The last valid value stays in use.",
    valleysRequired:
      "Each band needs a valley count that is a positive integer.",
  },
  model: {
    title: "Model",
    modelLabels: {
      spb: "SPB",
      skb: "SKB",
      dpb: "DPB",
      kpb: "SKB + SPB",
      kpbKaneSecond: "SPB + SKB",
      tpb: "TPB",
    },
    modelNames: {
      spb: "Single parabolic band",
      skb: "Single Kane band",
      dpb: "Double parabolic band",
      kpb: "Single Kane band + single parabolic band",
      kpbKaneSecond: "Single parabolic band + single Kane band",
      tpb: "Triple parabolic band",
    },
    bandRows: "Bands",
    bandType: (band: number) => `Band ${String(band)} type`,
    bandShape: (band: number) => `Band ${String(band)} dispersion`,
    shapes: { parabolic: "Parabolic", kane: "Kane" },
    shapeShort: { parabolic: "Par.", kane: "Kane" },
    kaneUnavailable: "Kane: not for archived DPB",
    kaneThreeBands: "Kane: one or two bands only; three bands are parabolic",
    addBand: "Add band",
    bandCard: {
      remove: (band: number) => `Remove band ${String(band)}`,
      lastBand: "At least one band is required",
      bandLimit: (limit: number) =>
        `The models take at most ${String(limit)} bands`,
      increase: (band: number) => `Increase N of band ${String(band)}`,
      decrease: (band: number) => `Decrease N of band ${String(band)}`,
      newReference: {
        title: (band: number) => `Remove band ${String(band)}?`,
        description: (reference: number) =>
          `Band ${String(reference)} becomes the reference band. Energies are re-measured from its edge.`,
        confirm: "Remove band",
        cancel: "Cancel",
      },
    },
    loading: "Loading the models…",
    loadFailed: "The models could not be loaded. Reload the page to try again.",
    bands: "Number of bands",
    fitMode: "Fit mode",
    scattering: "Scattering",
    // The mechanisms by name, everywhere they show; their ids stay in data and files only.
    scatteringNames: {
      acPh: "Acoustic phonons",
      dis: "Alloy disorder",
      acPhDis: "Acoustic phonons + alloy disorder",
      ionized: "Ionized impurities",
      acPhGB: "Acoustic phonons + grain boundaries",
      disGB: "Alloy disorder + grain boundaries",
      acPhDisGB: "Acoustic phonons + alloy disorder + grain boundaries",
    },
    grainBoundaries: "Grain boundaries",
    disabledReason: "not available until a known error is fixed.",
    disabledReasons: {},
    degeneracyHint:
      "Valley multiplicities are positive integers and are not fitted.",
    degeneracyInvalid:
      "N₁ and N₂ must be positive integers. The last valid value stays in use.",
    range: "Fit range, K",
    rangeMin: "T min, K",
    rangeMax: "T max, K",
    rangeInvalid:
      "The lower bound must be below the upper, and both above 0 K. The last valid range stays in use.",
  },
} as const;
