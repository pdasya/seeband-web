/**
 * Every text the app shows, in one place until U3 brings i18n.
 *
 * Add new text here rather than in a component, so that U3 can move it all at once.
 */
export const STRINGS = {
  explicitDpb: {
    unoccupiedBands:
      "For VB + VB, set E_F below the higher valence-band edge. For CB + CB, set E_F above the lower conduction-band edge.",
    carrierMismatch:
      "The chosen E_F gives the opposite carrier excess to the session's carrier type. Adjust E_F.",
    fermiRepresentation: "Explicit bands · Fermi energy",
    carrierType: "Carrier type",
    fermiHint:
      "Set E_F relative to Band 1 in Parameters. For VB + CB, E_F may lie inside the band gap.",
    fermiIdentity: (configuration: string, carrier?: string) =>
      `Parameterization: explicit_fermi_v1; configuration: ${configuration}${carrier === undefined ? "" : `; carrier type: ${carrier}`}`,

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
  appName: "SeeBand",
  calculation: {
    affectedList: (temperatures: readonly string[]) =>
      `${temperatures.join("; ")} K`,
    affectedRange: (first: string, last: string, count: number) =>
      `${first}–${last} K (${count} affected temperatures)`,
    reasons: {
      zero_measured_value:
        "A measured value is zero, so the percentage RMSE is undefined.",
      non_finite_result: "The calculation returned a non-finite value.",
      no_carriers:
        "Too few carriers at these temperatures for representable transport values.",
      calculation_failed: "The calculation failed for these values.",
    },
    curveUnavailable: (quantity: string, temperatures: string) =>
      `${quantity}: model curve unavailable at ${temperatures}. Gaps are left in the curve.`,
    rmseUnavailable: (quantity: string, temperatures: string) =>
      `RMSE, ${quantity}: unavailable at ${temperatures}. The model curve has its own availability.`,
  },
  // The link that the header's logo and name make, for a screen reader.
  appHomeLabel: "SeeBand, overview",
  appStage: "web · prototype",
  skipToContent: "Skip to content",
  navigation: {
    label: "Sections",
    overview: "Overview",
    fit: "Model fit",
    results: "Results",
    conventions: "Conventions",
    guide: "Guide",
  },
  feedback: {
    button: "Feedback",
    title: "Send feedback",
    description:
      "Report a problem or suggest an idea. It becomes an issue in the project's GitHub repository.",
    close: "Close",
    kind: "Kind",
    kinds: { bug: "Problem", idea: "Idea", question: "Question" },
    titleLabel: "Title",
    titlePlaceholder: "What happened, in a few words",
    descriptionLabel: "Description",
    descriptionPlaceholder:
      "What you did, what you expected and what you saw instead.",
    email: "Email",
    files: "Files",
    filesHint:
      "Data, tables, logs, images or PDFs that show the problem. At most 5 files, 4 MB each and 5.5 MB in all.",
    chooseFiles: "Choose files",
    removeFile: (name: string) => `Remove ${name}`,
    attachedHint:
      "The report also holds the app's state, its recent requests to the server with their data, and recent console errors, so that the problem can be traced.",
    send: "Send",
    sending: "Sending…",
    sent: "Thank you. Your feedback is issue",
    another: "Send more feedback",
    tooMany: (limit: number) => `At most ${String(limit)} files.`,
    tooLarge: (name: string) => `${name} is over 4 MB.`,
    tooLargeTotal: "The files are over 5.5 MB in all.",
    wrongType: (name: string) =>
      `${name} cannot be attached: only text, tables, logs, images and PDFs.`,
    unreadable: (name: string) => `${name} could not be read.`,
    missing: (fields: string) => `To send, fill in: ${fields}.`,
    missingTitle: "a title",
    missingDescription: "a description",
    missingEmail: "an email address such as name@example.org",
    filesNotStored:
      "The files could not be attached. The issue says so; we may ask you for them by email.",
    errors: {
      feedback_unavailable:
        "This server does not take feedback yet. Please open an issue on GitHub instead.",
      feedback_failed: "GitHub did not take the report. Try again in a minute.",
      rate_limited: "Too many reports for now. Try again later.",
      server_busy: "Other reports are being sent. Try again in a few seconds.",
      fallback: "The report was not sent. Try again.",
    },
  },
  parameters: {
    title: "Parameters",
    fixed: "not fitted",
    held: "held",
    hold: (symbol: string) => `Hold ${symbol} at its value in a fit`,
    // The three states of a row's fit lock (TDD §15.4), in the glossary's words.
    eligibleToFit:
      "Eligible to fit: a fit may move it. Lock it to keep its value.",
    heldByYou: "Held: a fit keeps this value. Unlock it to let a fit move it.",
    setByMode: (symbol: string) => `${symbol}: set manually in this mode`,
    setByModeHint:
      "Set manually in this mode: this fit mode does not fit it and uses the value you set. Where it still enters the model, the result depends on that value. A mode with more data may fit it.",
    about: (symbol: string) => `About ${symbol}`,
    // How a parameter is written. Any other shows its name, so a new one needs no change here.
    symbols: {
      band_mass: "m",
      mass_ratio: "m₂/m₁",
      band_offset_k: "Δ",
      m_eff: "m₂/m₁",
      band_gap: "E_g",
      fermi_energy: "E_F",
      kane_gap_ev: "E_K",
      m1: "m₁",
      // Three bands (#282): edges, masses and weights relative to band 1.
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
    // A longer name for the control, where the symbol alone hides what the value is.
    labels: {
      band_mass: "m*/mₑ",
    } as Record<string, string>,
    // Short hover texts: name; also known as …; unit. The formulas stay on the Conventions page,
    // and the description's meaning stays in Results and exports. The most specific text wins:
    // by model, then by bulk scattering law, then by name. A parameter with none of them shows
    // its meaning and unit.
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
          "Edge of band 2 from band 1; also known as the band offset Δ, or the band gap for VB + CB; in eV",
        "b2.edge_offset_k":
          "Edge of band 2 from band 1; also known as the band offset ΔE, or the band gap for VB + CB; in eV",
        "b3.edge_offset_k":
          "Edge of band 3 from band 1; also known as the band offset ΔE, or the band gap for VB + CB; in eV",
        fermi_energy:
          "Fermi energy at T = 0 from the edge of band 1; also known as the chemical potential at T = 0; in eV",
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
      "Wide exploration bounds are numerical allowances for a first look: band-edge separation ±5 eV, E_F ±8 eV, masses 0,005 to 100 mₑ on the sign of their start, |m₂/m₁| 0,001 to 1000, A 0,1 to 10⁷ S/m, F 3·10⁻⁴ to 10⁵ S/(m·K), B and G 10⁻⁴ to 10⁴. They say nothing of your sample: whether a parabolic band applies, which bounds suit it and how many valleys it has stay your judgment. Far from the defaults, deep Fermi-integral tails and the chemical-potential solve can fail or be unreliable. Start values, holds and N₁, N₂ stay as they are, and Default bounds restores the defaults.",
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
  clearResults: {
    button: "Clear results",
    title: "Clear all results?",
    description:
      "The fit result and the earlier runs of this session go. Data, parameters and settings stay.",
    confirm: "Clear results",
    cancel: "Cancel",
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
    // What each abbreviation stands for, on the Model badge's tooltip.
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
    // The band cards of the Model block.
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
  runs: {
    title: "Earlier runs",
    subtitle: (count: number) =>
      `${String(count)} fits of this session, each as it ended. Choose two to compare.`,
    oneRun: "One fit of this session so far. Run another to compare the two.",
    note: "Fits of this session, each kept as it was when it ended. Only a run marked as the current result is the result of the values now on the fit screen; the others are earlier fits.",
    runName: (number: number, time: string, what: string, current: boolean) =>
      `Run ${String(number)}, ${time}` +
      (what === "" ? "" : ` · ${what}`) +
      (current ? " · current result" : ""),
    runA: "Run A",
    runB: "Run B",
    table: "Runs compared",
    what: "Property",
    mode: "Fit mode",
    scattering: "Scattering",
    noScattering: "none",
    range: "Fit range",
    rangeValue: (low: string, high: string) => `${low}–${high} K`,
    interpolation: "Interpolation",
    on: "on",
    off: "off",
    coreVersion: "Core version",
    status: "Status",
    iterations: "Iterations",
    rmse: (symbol: string) => `RMSE ${symbol}`,
    none: "–",
    dashNote:
      "– : the run's mode or scattering has no such parameter, or the value is not known.",
    notOffered: "not offered by this server",
    sameRun: "Run A and run B are the same run. Choose another to compare.",
    otherPoints:
      "These runs were fit to different points: other data, another fit range, or interpolation. Their RMSE and parameters are not of the same points, and each chart shows the points of each.",
    bothRuns: "both runs",
    pointsOf: (run: string) => `Points fitted, ${run}`,
    chartDescription: (quantity: string, a: string, b: string) =>
      `${quantity} against temperature: the points each run was fit to, the curve of ${a} as a solid line, and that of ${b} dashed.`,
    curveFailed:
      "The curve of a run could not be calculated, so its RMSE and curve are missing.",
  },
  session: {
    archivedDpb:
      "Historical DPB settings are archived with the original session. Switching to DPB starts fresh explicit bands; the active SPB settings and result stay in use. To convert a historical DPB state, save that state with DPB selected in the original application, then open that file here.",
    open: "Open session",
    openHint:
      "Load a session file saved with Session to file, in place of this session",
    waitFirst:
      "A fit or a file is on its way. Let it finish, or stop it, before opening a session.",
    opening: "Opening the session file…",
    problems: {
      too_large: "This session file is too large to open.",
      not_json: "This file is not a session file: it is not JSON.",
      not_a_session: "This file is not a SeeBand session file.",
      newer_version:
        "This session file comes from a newer version of SeeBand Web. Open it there.",
      invalid:
        "This session file is damaged, or misses parts, so it was not opened.",
      checksum:
        "The contents of this session file do not match the checksum stored with them, so it is damaged or was edited, and was not opened.",
      read_failed: "This file could not be read.",
    },
    restored: (saved: string, app: string) =>
      `Opened from a session file saved ${saved} with SeeBand Web ${app}.`,
    restoredFit: (core: string) =>
      `Its fit is shown as it was, from core ${core}; nothing was fitted again.`,
    otherCore: (core: string) =>
      `This server runs core ${core}, which draws the curves. Run the fit again to compare.`,
    coreUnknown:
      "The server did not say which core it runs, so whether it draws the curves with the fit's own is not known.",
    stale:
      "The fit in the file used other inputs than this server gives now, as it can interpolate otherwise or no longer offer the mode, so it is not shown. Run the fit again.",
  },
  data: {
    title: "Data",
    subtitle: {
      separate:
        "Each file: T and the value, in the units its header names or the ones you choose. With neither: T in K, S in V/K, ρ in Ω·m or σ in S/m, R_H in m³/C.",
      single:
        "One table: a column for T, and for each quantity, in the units its header names or the ones you choose. With neither: T in K, S in V/K, ρ in Ω·m or σ in S/m, R_H in m³/C.",
    },
    dropHint: "Drop or browse",
    source: {
      label: "Data source",
      separate: "Separate",
      single: "One table",
    },
    interpolation: {
      title: "Interpolation",
      hint: "Chebyshev, degree 10, step ≈20 K",
      toggle: "Interpolate",
      toggleName: "Interpolate data",
      working: "Interpolating…",
      range: "Fit range",
      noRange: "The fit range is not known yet.",
      invalidRange:
        "This fit range cannot be interpolated. It must start above 0 K, and span 20 to 200000 K.",
      flags: {
        failed: "could not be interpolated, so a fit cannot use it.",
        // Why the server refused, by its reason code.
        failedBecause: {
          no_overlap:
            "its measured range does not overlap the fit range, so a fit cannot use it.",
          overlap_too_short:
            "its measured range overlaps the fit range too little to interpolate, so a fit cannot use it.",
          fit_failed:
            "the polynomial could not be fitted to its data, so a fit cannot use it.",
        },
        notFinite: "the polynomial overflowed, so a fit cannot use it.",
        noMeasuredPoints:
          "no measured point lies in the fit range, so every value comes from the polynomial alone, which can be far off between measurements.",
        rangeLimited: (minK: string, maxK: string) =>
          `the measured range limits interpolation to ${minK}–${maxK} K, and a fit uses only that.`,
        extrapolated:
          "the grid goes beyond the data, so some values are made up.",
        underdetermined: "too few points set the polynomial.",
      },
    },
    single: {
      dropTitle: "A table with several columns",
      rows: "rows",
      columns: "columns",
      column: "Column",
      columnRole: "Quantity for column",
      mapTitle: "Column mapping",
      mapHint: "Detected from the header. Change it if needed.",
      ignore: "Ignore",
      notFound: "not found",
      preview: "Preview, first rows",
      errorTitle: "Check the mapping.",
      fileErrorTitle: "Check the file.",
      noQuantity: "No column holds a quantity yet. Choose one above.",
    },
    reading: "Reading…",
    remove: "Remove file",
    cancel: "Cancel reading",
    points: "points",
    line: "Line",
    column: "Column",
    andMore: "More problems:",
    demoSource: "Demo data",
    bar: {
      loaded: "Data loaded",
      details: "Show",
      hide: "Hide",
      points: (symbol: string, points: number) =>
        `${symbol} · ${String(points)} pts`,
      notLoaded: (symbol: string) => `${symbol} · missing`,
      checkUnit: (symbol: string) => `${symbol} · check unit`,
      checkTemperature: "T · check the unit",
      // Read by a screen reader only, before the file name of the sample.
      sample: "Sample: ",
    },
    // The Data block's slots and footer.
    removeFileOf: (title: string) => `Remove ${title} file`,
    temperatureUnitOf: (title: string) => `Temperature unit, ${title}`,
    quantityUnitOf: (title: string) => `${title} unit`,
    slotSummary: (points: number, low: string, high: string) =>
      `${String(points)} points · ${low}–${high} K`,
    // The first row in familiar units, to check the units chosen for it.
    firstRowCheck: (values: string) => `Row 1: ${values}`,
    unusualUnit: " — unusual, check unit",
    unitsHint: "Units from the file header; otherwise K, V/K, Ω·m (S/m), m³/C",
    finish: "Finish data loading",
    finishNeedsData: "Load at least one file",
    demoLoading: "Loading the demo data…",
    demoFailed:
      "The demo data could not be loaded. Reload to try again, or load your own data.",
    demoClear: "Clear demo data",
    demoTry: "Try demo data",
    demoNoticeOther: "These are demo data, not a measurement.",
    demoNotices: {
      "demo_dataset.synthetic":
        "Synthetic data, generated with the DPB model and added noise. They are not a measurement of any material.",
    },
    oneFile: "Drop one file at a time.",
    noHeaderQuestion:
      "This file has no column names. Choose what its columns hold.",
    nameSuggests: (title: string) => `Its name suggests ${title}.`,
    headerMismatchQuestion:
      "The column names of this file do not match its columns. Choose what its columns hold.",
    belowZeroForRho:
      "Some values are below 0, which a resistivity cannot have.",
    readAsLabel: "Load resistivity or conductivity",
    readAsNote: "The fit uses ρ = 1/σ, which the server computes.",
    unitGroups: { metre: "Per metre", centimetre: "Per centimetre" },
    readAsInverse: "read as ρ = 1/σ",
    /** The symbol of ρ where it is 1/σ of a σ file, as an RMSE of it compares with 1/σ. */
    inverseSigma: "ρ = 1/σ",
    belowZeroForSigma:
      "Some values are 0 or below, which a conductivity cannot have.",
    chooseColumns: (symbol: string) =>
      `Choose the column that holds ${symbol}, or another quantity. The file loads once T and one quantity are chosen.`,
    slotBusy: (title: string) =>
      `The slot of ${title} has a file on its way. Finish there first, or choose another quantity.`,
    slotTaken: (title: string) =>
      `The slot of ${title} holds a file. Remove it first, or choose another quantity.`,
    tryAgain: "Try again",
    tableSize: (rows: number, columns: number) =>
      `${String(rows)} rows · ${String(columns)} columns`,
    quantityNotFound: "This file has no column for this quantity.",
    tooManyRows: "This file has more than 2000 rows.",
    rateLimited: "Too many files in a short time. Try again in a minute.",
    networkError: "The server could not be reached. Check your connection.",
    parseFailed: "The file could not be read. Try again.",
    serverUnavailable:
      "The server is not responding, so the file was not read. Try again shortly.",
    serverBusy:
      "The server is busy with other calculations, so the file was not read. Try again shortly.",
    uploadTooSlow:
      "The file took too long to send. Check the connection and try again.",
    fileProblems: {
      wrong_file_type: "Choose a .txt, .csv or .dat file.",
      file_too_large: "This file is too large.",
      read_failed: "This could not be read. Choose a single file.",
    },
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
    unitOf: (name: string) => `Unit of ${name}`,
    temperature: "Temperature",
    inSi: (written: string, si: string) => `${written} = ${si} in SI`,
    checkUnitTitle: "Check the unit",
    confirmUnit: "Values are right",
    /** The button's name, which starts with its text and says whose values it confirms. */
    confirmUnitOf: (symbols: string) => `Values are right for ${symbols}`,
    hallSignNotice: (positive: boolean) =>
      positive ? "R_H > 0, S says n-type" : "R_H < 0, S says p-type",
    flipSign: "Flip sign",
    signFlipped: "Sign flipped",
    undoFlip: "Undo",
    flipSignLabel: "Flip sign of R_H",
    undoFlipLabel: "Undo sign flip of R_H",
    unitConfirmed:
      "You confirmed these values despite the unit check, so a fit uses them as they are.",
    /** The name of a unit select whose unit is SI only because nothing named one. */
    unitAssumedOf: (name: string, unit: string) =>
      `Unit of ${name}: ${unit}, assumed`,
    unitAssumedNamed: (name: string, unit: string) =>
      `${name}: ${unit}, assumed`,
    firstRow: (values: string) => `First row: ${values}`,
    temperatureRanges: {
      title: "Check the unit of T",
      shifted: (lower: string, higher: string, lowerSymbol: string) =>
        `T of ${lower} is about 273 K below T of ${higher} at both ends, as when T in °C is read as K. If the file of ${lowerSymbol} gives T in °C, choose °C for its T. If both give T in K, nothing needs to change.`,
    },
    // Which way a wrong unit most likely went, by quantity, when values read in SI look far off.
    // Values far outside a quantity's usual size, by which limit they pass. Only a hint names a
    // unit to choose, where the usual lab unit read as SI would give that side.
    implausible: {
      size: { above: "larger", below: "smaller" },
      names: {
        seebeck: "Seebeck coefficient",
        resistivity: "resistivity",
        conductivity: "conductivity",
        hall: "Hall coefficient",
      },
      inSi: (size: string, name: string, unit: string) =>
        `These values are far ${size} than any usual ${name} in ${unit}, the unit assumed.`,
      hints: {
        seebeck: { above: "If the file is in µV/K or mV/K, choose it." },
        resistivity: {
          above:
            "If the file is in Ω·cm, mΩ·cm, µΩ·m or µΩ·cm, choose it. If the column holds σ, remove the file and load it as σ instead. Each unit gives other values in SI, so check the first row.",
        },
        conductivity: { below: "If the file is in S/cm, choose S/cm." },
        hall: { above: "If the file is in cm³/C, choose cm³/C." },
      } as Partial<Record<string, Partial<Record<"above" | "below", string>>>>,
      checkColumn:
        "Check that the column holds this quantity, and the unit its values are in.",
      inChosenUnit: (size: string, unit: string) =>
        `These values are far ${size} than any usual size in ${unit}, the unit chosen. Check that the file is in ${unit}, or choose the unit it is in.`,
      inHeaderUnit: (size: string, unit: string) =>
        `These values are far ${size} than any usual size in ${unit}, the unit the header names. Check the file: its header may name the wrong unit.`,
    },
    quantities: {
      seebeck: { symbol: "S", title: "Seebeck coefficient", unit: "V/K" },
      resistivity: { symbol: "ρ", title: "Resistivity", unit: "Ω·m" },
      conductivity: { symbol: "σ", title: "Conductivity", unit: "S/m" },
      hall: { symbol: "R_H", title: "Hall coefficient", unit: "m³/C" },
    },
    issues: {
      no_data: "No rows of numbers.",
      wrong_encoding: "This text has unreadable characters. Save it as UTF-8.",
      line_too_long: "This line is too long.",
      too_many_problems: "Too many problems. Stopped here.",
      too_few_columns: "This row has one number.",
      wrong_column_count: "This row has a different number of columns.",
      missing_value: "An empty field.",
      not_numeric: "A value that is not a number.",
      not_finite: "A value that is not finite.",
      decimal_comma: "This looks like decimal commas. Use a decimal point.",
      too_few_rows: "Fewer than 2 rows.",
      missing_temperature: "No column holds the temperature.",
      non_positive_temperature:
        "A temperature of 0 K or below. If this column is in °C, choose °C for it.",
      negative_resistivity:
        "A resistivity below 0, which no measurement gives.",
      non_positive_conductivity:
        "A conductivity of 0 or below, which has no resistivity.",
      resistivity_and_conductivity:
        "A file can hold ρ or σ, not both. Choose one of them.",
      repeated_role: "A quantity is assigned twice.",
      preamble_skipped: "A line of text before the header was left out.",
      header_mismatch: "The header has a different number of columns.",
      unit_differs: "A column in a unit SeeBand cannot read was not used.",
      unit_assumed:
        "Its header names a unit SeeBand cannot read, so the values are read in SI. Choose the unit they are in, or convert the column to one listed here.",
      unit_not_allowed: "This unit does not fit the quantity of this column.",
      implausible_magnitude:
        "These values are far from any usual size for this quantity. Check the unit of this column.",
      repeated_header: "A second column for one quantity was not used.",
      columns_need_assigning: "More than two columns with no header.",
      expected_not_found: "This file has no column for this quantity.",
      no_quantity: "No column holds a quantity.",
      few_rows:
        "Fewer than 6 temperatures, so a neural net guess means little.",
      unsorted_temperature:
        "Rows were not in order of T, and have been sorted.",
      duplicate_temperature: "A temperature is repeated.",
    },
  },
  chart: {
    saveImage: (name: string) => `Save ${name} as an image`,
    saveImageHint: "Save as image",
    beyondSpan:
      "A model curve lies beyond the span this chart draws, far past what real samples give, so it does not show.",
    saveImageFailed: "The chart could not be saved as an image.",
    temperatureAxis: "T, K",
    failed: "The chart could not be shown. Try reloading the page.",
    // The model curve beyond the fit range, which was not fitted there (#353).
    beyondFitRange: {
      label: "outside the fit range, not fitted",
      description: (minK: string, maxK: string) =>
        `The thinner, faded line is the model outside the fit range of ${minK}–${maxK} K, which was not fitted.`,
    },
    tabs: {
      seebeck: "Seebeck S(T)",
      conductivity: "Conductivity σ(T)",
      resistivity: "Resistivity ρ(T)",
      hall: "Hall coefficient R_H(T)",
      chemical_potential: "Chemical potential μ(T)",
      thermal_conductivity: "Thermal conductivity κ_e(T)",
      bipolar_thermal_conductivity: "Bipolar thermal conductivity κ_bip(T)",
      lorenz_number: "Lorenz number L(T)",
      bands: "Band contributions",
      carrier_concentration: "Carrier concentration by band",
      power_factor: "Power factor S²σ(T)",
      hall_mobility: "Hall mobility μ_H(T)",
      weighted_mobility: "Weighted mobility μ_w(T)",
      pisarenko: "Pisarenko S(n_H)",
      jonker: "Jonker S(σ)",
      band_diagram: "Band diagram E(k)",
    },
    panelLabel: (index: number) => `Chart ${String(index)}`,
    panelSelect: (index: number) => `Quantity shown in chart ${String(index)}`,
    bandGapMetric: (gap: string, unit: string) => `E_g = ${gap} ${unit}`,
    conductivityDescription: "Chart of σ against temperature",
    conductivityPoints: "1/ρ of the data",
    conductivityPointsFromSigma: "σ data",
    conductivityPointsFromSigmaNote:
      "Points are the loaded σ data in the fit range, as 1/ρ of the ρ = 1/σ a fit uses. The line is the model's σ.",
    conductivityPointsInterpolated: "1/ρ of the interpolated data",
    conductivityPointsNote:
      "Points are 1/ρ of the ρ data in the fit range, which the server calculates. The line is the model's σ.",
    conductivityNote:
      "The model's σ only: measured points would be 1/ρ, which the ρ data give.",
    diagramCurves: {
      band_1_energy_k: "Band 1",
      band_2_energy_k: "Band 2",
      band_3_energy_k: "Band 3",
      fermi_energy_k: "E_F",
      fermi_energy_lower_k: "E_F lower endpoint",
      fermi_energy_upper_k: "E_F upper endpoint",
    },
    wavevectorAxis: "k",
    diagramDescription: "Local parabolic band energies against wavevector",
    diagramReferenceMass:
      "The curvature scale is illustrative. Without Hall data the size of band 1's mass is not set by the data, so it is assumed to be mₑ.",
    axes: {
      seebeck: "S, µV/K",
      resistivity: "ρ, µΩ·m",
      hall: "R_H, m³/C",
      chemicalPotential: (unit: string) => `μ, ${unit}`,
      energy: (unit: string) => `E, ${unit}`,
      conductivity: "σ, S/m",
      thermalConductivity: "κ_e, W/(m·K)",
      thermalConductivityBipolar: "κ, W/(m·K)",
      lorenz: "L / (10⁻⁸ W·Ω/K²)",
      carrierConcentration: "|n|, cm⁻³",
      powerFactor: "S²σ, µW/(cm·K²)",
      mobility: "μ, cm²/(V·s)",
      weightedMobility: "μ_w, cm²/(V·s)",
      hallDensity: "n_H, cm⁻³",
      conductivityLog: "σ, S/m",
    },
    quantityTabs: {
      seebeck: {
        description: "Chart of S against temperature",
        notInMode: "The S model is not calculated in this fit mode.",
      },
      resistivity: {
        description: "Chart of ρ against temperature",
        notInMode: "The ρ model is not calculated in this fit mode.",
      },
      hall: {
        description: "Chart of R_H against temperature",
        notInMode: "The R_H model is not calculated in this fit mode.",
      },
    },
    chemicalPotential: "μ",
    chemicalPotentialDescription:
      "Chart of the chemical potential μ against temperature, with band edges",
    bandEdge: "band edge",
    band1Top: "band 1 top",
    band2Bottom: "band 2 bottom (E_g)",
    band1Edge: "band 1 edge",
    band2Edge: "band 2 edge (Δ)",
    bandsDescription:
      "Chart of the total S and the contribution of each band against temperature",
    totalS: "Total S",
    band1Contribution: "band 1 contribution",
    band2Contribution: "band 2 contribution",
    band3Contribution: "band 3 contribution",
    notInThisMode: {
      title: "Not available in this mode",
      text: "This fit mode has no such curve.",
    },
    modelLoading: {
      title: "Loading the model",
      text: "The model curve appears once the model descriptions have loaded.",
    },
    noModelCurve: {
      title: "No model curve",
      text: "This fit mode is unavailable, or the temperature range is not set, so no curve is calculated.",
    },
    unavailable: {
      single_band: {
        title: "DPB only",
        text: "Band contributions are computed for the two-parabolic-band model.",
      },
      needs_resistivity: {
        title: "Needs ρ(T)",
        text: "This curve takes the scattering, which only a fit mode with ρ finds.",
      },
      needs_hall: {
        title: "Needs R_H(T)",
        text: "This curve takes R_H and the band mass, which only a fit mode with R_H finds.",
      },
      kane_band: {
        title: "Not for a Kane band",
        text: "The weighted mobility is defined for a parabolic band.",
      },
      needs_band_types: {
        title: "DPB with band types only",
        text: "The weighted mobility is offered for the DPB with VB/CB band types, which this app uses.",
      },
      not_on_desktop: {
        title: "Not in SeeBand",
        text: "The desktop application has no such curve for this model.",
      },
    },
    thermalConductivity: "κ_e = LσT",
    thermalConductivitySommerfeld: "κ_e = L₀σT, L₀ constant",
    thermalConductivityDescription:
      "Chart of κ_e against temperature, from the model L and from the constant L₀",
    thermalConductivityBipolar: "κ_bip",
    thermalConductivityWithBipolar: "κ_e + κ_bip",
    thermalConductivityBipolarDescription:
      "Chart of the model's bipolar thermal conductivity, and of κ_e + κ_bip, against temperature",
    thermalConductivityBipolarNote:
      "Model estimate of the heat carried between bands with different S, Σwᵢ(Sᵢ − S)²σT; least certain far above the S maximum. The lattice part is not modelled.",
    oneBandNoBipolar: {
      title: "One band",
      text: "A single band carries no bipolar heat.",
    },
    lorenz: "L",
    lorenzDegenerate: "degenerate limit",
    lorenzNondegenerate: "nondegenerate limit",
    lorenzNondegenerateParabolic: "nondegenerate limit, parabolic band",
    lorenzDescription:
      "Chart of the Lorenz number against temperature, in 10⁻⁸ W·Ω/K²",
    lorenzNote:
      "L = κ_e/(σT). It tends to L₀ = π²/3 (k_B/e)² = 2.44 × 10⁻⁸ W·Ω/K² for a degenerate band, and for a nondegenerate one to 2 (k_B/e)² = 1.49 × 10⁻⁸ W·Ω/K² with acoustic phonons or alloy disorder and to 4 (k_B/e)² = 2.97 × 10⁻⁸ W·Ω/K² with ionized impurities.",
    lorenzKaneNote:
      "L = κ_e/(σT). It tends to L₀ = π²/3 (k_B/e)² = 2.44 × 10⁻⁸ W·Ω/K² for a degenerate band. The lower grey curve is the nondegenerate limit at this E_K: 2 (k_B/e)² for a parabolic band, and lower as k_BT/E_K grows.",
    lorenzKaneParabolicNote:
      "The solid line is L = w₁L₁ + w₂L₂, each band's own L, the dashed lines, weighted by wᵢ = σᵢ/σ. It leaves out the bipolar heat current. The upper grey line is the degenerate limit of any band, the lower one, 2 (k_B/e)², the nondegenerate limit of a parabolic band. The Kane band's limit is lower and falls as k_BT/E_K grows, so its L and the total can lie below this line.",
    lorenzTwoBandsNote:
      "The solid line is L = w₁L₁ + w₂L₂, each band's own L, the dashed lines, weighted by wᵢ = σᵢ/σ. It leaves out the bipolar heat current. The grey lines are one band's degenerate and nondegenerate limits.",
    lorenzThreeBandsNote:
      "The solid line is L = w₁L₁ + w₂L₂ + w₃L₃, each band's own L, the dashed lines, weighted by wᵢ = σᵢ/σ. It leaves out the bipolar heat current. The grey lines are one band's degenerate and nondegenerate limits.",
    thermalConductivityNote:
      "The electronic part only, without the bipolar part; the lattice part is not modelled. The dashed line uses the constant L₀ = 2.44 × 10⁻⁸ W·Ω/K² with the same σ, for comparison.",
    carrierConcentrationDescription:
      "Chart of the carrier concentration of each band against temperature, as its magnitude on a log axis. The legend says whether a band holds holes or electrons.",
    carriersOfBand: (band: string, carriers: "holes" | "electrons") =>
      carriers === "holes" ? `${band}, holes (h⁺)` : `${band}, electrons (e⁻)`,
    carrierConcentrationRelative:
      "With no R_H data, n uses m₁ = 1, so its size is not measured. Compare the bands, not the values.",
    carrierConcentrationRelativeThreeBands:
      "With no R_H data, n uses the m₁ you set, so its size is not measured. Compare the bands, not the values.",
    band1: "band 1",
    band2: "band 2",
    band3: "band 3",
    // A band of three, named by its type, as "band 2 (CB)".
    compositionBand: (band: number, kind: string) => `band ${band} (${kind})`,
    // The weighted share wᵢSᵢ of band i of three in S, as "band 2 (CB) contribution".
    compositionContribution: (band: number, kind: string) =>
      `band ${band} (${kind}) contribution`,
    // The edge of band i of three on μ: a valence band's top, a conduction band's bottom.
    compositionEdge: (band: number, kind: string, valence: boolean) =>
      `band ${band} ${valence ? "top" : "bottom"} (${kind})`,
    // Power factor, mobilities, Pisarenko and Jonker (#7, #11 of the backlog).
    powerFactorDescription:
      "Chart of the power factor S²σ against temperature, of the model and of S²/ρ of the data",
    powerFactorPoints: "S²/ρ of the data",
    hallMobilityDescription:
      "Chart of the Hall mobility σ|R_H| and each band's drift mobility against temperature",
    hallMobilityPoints: "|R_H|/ρ of the data",
    hallMobilityModel: "Model μ_H = σ|R_H|",
    driftMobility: (band: string) => `${band} drift μ_d`,
    phononMobility: (band: string) => `${band}, phonons`,
    disorderMobility: (band: string) => `${band}, disorder`,
    weightedMobilityDescription:
      "Chart of each band's weighted mobility against temperature, with Snyder's estimate from S and ρ",
    weightedMobilityPoints: "Snyder from S, ρ data",
    weightedMobilitySnyder: "Snyder from model S, ρ",
    sweepTemperature: "T",
    sweepTemperatureLabel: "T, temperature of the chart, K",
    sweepTemperatureUnit: "K",
    sweepTemperatureInvalid: "Enter a temperature above 0 and up to 5000 K.",
    sweepModel: "Model, doping varied",
    sweepSpb: (band: number) => `SPB, DOS mass of band ${String(band)}`,
    sweepPoint: (temperature: string) => `Data at ${temperature} K`,
    pairedInterpolated: {
      seebeck: "S is interpolated onto the ρ temperatures.",
      hall: "R_H is interpolated onto the ρ temperatures.",
    },
    sweepOutsideFit: "This temperature is outside the fit range.",
    sweepNoPoint: (temperature: string) =>
      `The data do not reach ${temperature} K, so no point is drawn.`,
    pisarenkoDescription: (temperature: string) =>
      `Chart of S against the Hall density n_H at ${temperature} K, with only the doping changed`,
    jonkerDescription: (temperature: string) =>
      `Chart of S against σ on a log axis at ${temperature} K, with only the doping changed`,
    mobilityScattering: {
      title: "acPh, dis or acPhDis only",
      text: "Mobilities are drawn for acoustic phonons, alloy disorder or their mix.",
    },
    dataSeries: "Series",
    model: "Model",
    measurements: "Measurements",
    measurementsDemo: "Measurements (demo)",
    measurementsFromSigma: "1/σ of the σ data",
    resistivityFromSigmaNote:
      "Points are 1/σ of the loaded σ data, which the server calculates. The fit and its RMSE use them as ρ.",
    interpolated: "Interpolated",
    updating: "Updating…",
    lastCurveStays: "The last curve stays on the chart.",
    noResult: "The calculation has no result for these parameters.",
    calculationDetails: {
      chemical_potential_zero_mass:
        "The calculation needs a nonzero band mass in SPB or a nonzero mass ratio m₂/m₁ in DPB.",
      chemical_potential_spb_fermi_energy:
        "At T = 0 this band has no carriers with these values. Set E_F above 0 for m > 0 or below 0 for m < 0.",
      chemical_potential_dpb_fermi_energy:
        "At T = 0 neither valence band has hole carriers with these values. Set E_F below the higher band edge, max(0, E_g).",
      no_chemical_potential:
        "The model has no finite chemical potential for these band parameters.",
    },
    rateLimited: "Too many updates in a short time. Trying again shortly.",
    rateLimitedWait:
      "Too many updates in a short time. Change a value to try again.",
    busy: "The server is busy with other calculations. Trying again shortly.",
    networkError: "The server could not be reached.",
    serverUnavailable: "The server is not responding.",
    calcFailed: "The curve could not be calculated.",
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
  fit: {
    algorithm: {
      unknown: "Unknown",
      provenance: (algorithm: string) => `Fitting method: ${algorithm}`,
      bandsFromGrid: (
        points: number,
        kept: boolean,
        symbols: string,
        band: number,
      ) =>
        `Band ${String(band)} chosen on a grid of ${String(points)} offsets and mass ratios by the χ² of ${symbols}; ${kept ? "kept" : "not needed"}`,
      bandsFromGrids: (
        points: number,
        searched: readonly [number, number],
        kept: readonly number[],
        settled: boolean,
        symbols: string,
      ) =>
        `Bands ${String(searched[0])} and ${String(searched[1])} placed one at a time on grids of ${String(points)} offsets and mass ratios by the χ² of ${symbols}; kept: ${kept.length === 0 ? "none" : kept.join(", ")}${settled ? "" : "; places not settled"}`,
      bandsFromSeebeck: (names: string) =>
        `Two steps: ${names === "" ? "band parameters" : names} from S alone, assuming every band scatters alike (ionized impurities and held weights: as started or held), then the other parameters with those held`,
    },
    diagnostics: {
      title: "Numerical diagnostics",
      terminationReasons: {
        conditional_stage_optima: "Conditional stage optima reached",
        cycle_or_stall: "Cycle or stall detected",
        stages_conflict:
          "The fit steps undo each other: the last sweep fits the data as a whole much worse than an earlier one did. The values shown are the last sweep's",
        derivative_search_stall:
          "A better trial could not pass derivative validation",
        non_finite_prediction:
          "A stage optimum left another quantity without a finite value, as when a band vanishes",
        callback: "Stopped by request",
        sweep_budget: "Iteration budget reached",
        evaluation_budget: "Evaluation budget reached",
        numerical_failure: "Numerical failure",
      },
      // The shared engine names the start its best solution came from.
      engineTermination: (start: string) => `Converged, best solution ${start}`,
      otherTermination: "Other numerical stop",
      consistent: "Stages consistent at the returned parameters",
      inconsistent: "Stages are not consistent at the returned parameters",
      termination: (reason: string) => `Termination: ${reason}`,
      effort: (evaluations: number, recoveries: number) =>
        `${String(evaluations)} evaluations; ${String(recoveries)} recoveries`,
      engineEffort: (evaluations: number, outside: number) =>
        `${String(evaluations)} evaluations; ${String(outside)} ${outside === 1 ? "start" : "starts"} outside the model's domain, not refined`,
      residual: (
        quantity: string,
        rmse: string,
        unit: string,
        relative: string,
      ) => `${quantity}: RMSE ${rmse} ${unit}; relative L2 ${relative}`,
      residualInputs:
        "Fit-input residuals (including interpolated points when used)",
      unavailable: "not defined for a zero signal",
      unidentified: (names: string) => `Not identified: ${names}`,
      identifiability: {
        title:
          "Local identifiability, from the Jacobian of all fitted data at these values",
        condition: (ratio: string) =>
          `Smallest to largest singular value: ${ratio}`,
        rankDeficient:
          "Rank deficient: some combination of parameters has no effect on the data.",
        noise:
          "Noise level of each quantity estimated from its own residuals, so it includes any model error. Standard errors are local estimates, not confidence intervals, and hold any parameter at a bound or held where it is, so they can be too small.",
        scaledNoise:
          "Noise of each quantity from the stated errors, scaled up by the residuals where they are larger and never down. Standard errors are local estimates, not confidence intervals, and hold any parameter at a bound or held where it is, so they can be too small.",
        exact:
          "A quantity fits exactly, so standard errors are not assessed; rank and correlations still are.",
        parameter: (symbol: string, error: string | null, finding: string) =>
          error === null
            ? `${symbol}: ${finding}`
            : `${symbol}: relative standard error ${error} %; ${finding}`,
        identification: {
          identified: "no sign of weak determination",
          weakly_identified: "weakly determined",
          not_determined: "not determined",
          not_assessed: "not assessed",
        },
        reasons: {
          rank_deficient: "no independent effect on the data",
          error_above_100_percent: "error above 100 %",
          error_above_10_percent: "error above 10 %",
          error_above_half_bound_width: "error above half the bound width",
          correlation_above_0_99: "|correlation| above 0.99",
          no_derivative: "no derivative within the bounds",
          band_unseen:
            "band too far from E_F for the data to see: moving it further out changes no curve beyond the noise",
          band_probe_failed:
            "band far from E_F, and moving it further out could not be calculated",
          partner_at_bound:
            "only its ratio with a crossover at its bound is fitted: the bound, not the data, sets it",
          partner_loose_at_bound:
            "moving it 10 % together with a crossover at its bound changes no curve beyond the noise: no error is shown, since it would depend on that bound",
          doping_sign_undetermined:
            "within its error the carriers could be electrons or holes: E_F at 0 K jumps across the gap there",
          doping_level_undetermined:
            "within its error the net doping could be zero",
          depends_on_undetermined:
            "depends on a band parameter the data do not determine",
        },
        correlated: (first: string, second: string, value: string) =>
          `Correlation of ${first} and ${second}: ${value}`,
      },
      stability: {
        run: "Check profiles and fit-range stability",
        running: "Checking…",
        hint: "Refits these data on a lower and an upper part of the temperature range, and profiles each weakly determined parameter. It runs as a fit does and takes up to a few minutes. The values of this fit do not change.",
        failed: (message: string) => `The check failed: ${message}`,
        progress: {
          centre: "Refitting from these values…",
          sub_range: "Refitting on a sub-range…",
          profile: (symbol: string) => `Profiling ${symbol}…`,
        },
        centreNotConverged: (status: string) =>
          `The refit from these values ended as “${status}”, so nothing else was assessed.`,
        incomplete:
          "Time ran out before every check ended; only what ended is shown.",
        subRangesTitle: "Fit-range stability",
        subRangeName: { lower: "Lower part", upper: "Upper part" },
        subRange: (name: string, from: string, to: string, outcome: string) =>
          `${name}, ${from} to ${to} K: ${outcome}`,
        skipped: {
          too_few_points: "too few points, not refitted",
          not_converged: "the refit did not converge",
          budget: "not refitted, time ran out",
        },
        converged: "converged",
        change: (symbol: string, change: string, finding: string) =>
          `${symbol}: changed by ${change}; ${finding}`,
        ratio: (ratio: string) => `${ratio} standard errors`,
        findings: {
          consistent: "within 3 standard errors",
          range_dependent: "depends on the fit range",
          at_bound: "ended at a bound",
          conditional:
            "not judged, as another parameter ended at a bound on this part",
          not_assessed: "no standard error to compare with",
        },
        rangeDependent: (symbols: string) =>
          `Depends on the fit range: ${symbols}. These values describe the chosen range, not the sample as a whole.`,
        noRangeDependence:
          "No parameter moved by more than 3 standard errors on either part. This does not show that the model describes the sample.",
        profilesTitle:
          "Profiles: where all the data fit worse by Δχ² = 3.84 with the parameter held",
        profilesNote:
          "Each profile holds one parameter and refits all others to all the data together, with the noise level above fixed. These ranges show how far the data hold a parameter; they are not confidence intervals.",
        noProfiles: "No parameter was flagged, so none was profiled.",
        profile: (symbol: string, lower: string, upper: string) =>
          `${symbol}: ${lower} to ${upper}`,
        ends: {
          bound: "the bound (bounded by the range)",
          not_reached: "not reached in the steps taken",
          solve_not_converged: "unknown, a refit did not converge",
          budget: "unknown, time ran out",
        },
        betterStart: (symbol: string, value: string, delta: string) =>
          `With ${symbol} held at ${value}, all the data fit better than at this result, by Δχ² = ${delta}. This result is not the best fit within the bounds.`,
        useStart: "Use these values as the start",
        useStartHint:
          "Using them replaces the start values and clears this result; run the fit again to refit from them with the same method and bounds.",
      },
      notAssessed:
        "Physical adequacy and parameter uncertainty have not been assessed.",
      stalled:
        "The numerical fit stalled. These are usable endpoint values, not a converged result.",
      settled:
        "The numerical stop criteria were met; physical adequacy and uncertainty have not been assessed.",
      boundLimited: (names: string) =>
        `The bounds of ${names} hold this fit: the stage that fits each of them would still improve past its bound, with the other parameters held where they are. The fit stopped there, so better values may exist inside or beyond the bounds. Widen these bounds if the physics allows it, or try other starts.`,
      engineBoundLimited: (names: string) =>
        `The bounds of ${names} hold this fit: lifting each one would lower χ² by at least 1. The fit stopped there, so better values may exist beyond the bounds. Widen these bounds if the physics allows it.`,
      boundLimitedShort: (names: string) => `Limited by the bounds of ${names}`,
    },
    review: {
      title: "Accept the fit assumptions",
      hint: "A fit stays within these bounds and uses these valley multiplicities. The values shown are starting assumptions, not values for your sample: enter your own or accept them as they are.",
      hintNoValleys:
        "A fit stays within these bounds. The values shown are starting assumptions, not values for your sample: enter your own or accept them as they are.",
      valleys: "Valley multiplicities, N₁ and N₂",
      fixed: "fixed by this mode",
      again:
        "The bounds or multiplicities changed since they were accepted, so Run fit asks again.",
      accept: "Accept and run fit",
      cancel: "Cancel",
      close: "Close",
    },
    pageTitle: "Model fit",
    data: "Data",
    charts: "Charts",
    result: "Result",
    panelTitle: "Fit",
    guess: "Initial guess",
    guessHint:
      "Estimate start values from the data in the fit range: carrier type from the sign of S, then a quick fit on a few points. Held values stay.",
    guessUnsupported: {
      scattering_not_supported:
        "The DPB neural estimate is unavailable for ionized impurities. Set start values manually.",
      sign_change:
        "S(T) changes sign; a single-band estimate is unavailable. Try DPB.",
      too_few_temperatures:
        "At least three distinct usable temperatures are needed.",
      zero_seebeck: "Zero Seebeck does not determine a finite Fermi energy.",
    },
    guessNumericalBadge: "· from the data",
    guessUnavailable: "Initial guess is not available for legacy DPB",
    guessNeedsData: "Load S data to estimate start values",
    guessUnitInDoubt:
      "Check the unit of S first, or confirm under Data that its values are right",
    guessNet: (minK: string, maxK: string) => `· net ${minK}–${maxK} K`,
    guessNoNet: (firstK: string, lastK: string, available: string) =>
      `No neural net covers ${firstK}–${lastK} K, so the values stay as they are. The nets cover ${available}.`,
    guessNotFinite:
      "The neural net gave no usable values for these data, so the values stay as they are.",
    guessNeedsMass:
      "The neural net predicts m₂/m₁ of about 0, which cannot be calculated, so the values stay as they are. Set a mass by hand.",
    guessFailed:
      "The initial guess could not be calculated, so the values stay as they are.",
    guessLimited:
      "Too many initial guesses in a short time, so the values stay as they are. Try again in a moment.",
    guessWarnings: {
      estimate_at_bound:
        "The estimate reached a search bound; inspect the curve before fitting.",
      large_estimate_residual:
        "The estimated curve has an RMS residual above 20% of the measured RMS signal. This is a quality heuristic, not a band-count diagnosis.",
      unsorted_temperature:
        "The rows were not in order of T, so they were sorted first.",
      underdetermined_fit:
        "These data have too few temperatures to set the net's input, so its values mean little.",
    },
    reset: "Reset",
    run: "Run fit",
    stop: "Stop",
    queued: "waiting in the queue",
    atIteration: (iteration: number) => `iteration ${String(iteration)}`,
    // A nested fit's event: a grid point, a refinement, or the one-band fit.
    gridPoint: (point: string) => `grid ${point}`,
    gridRefining: "refining",
    gridOneBand: "one band",
    stoppedAt: (iteration: number) => `at iteration ${String(iteration)}`,
    trend: {
      label: (stage: string) => `χ² by iteration, log scale; now ${stage}`,
      chi2: (value: string) => `χ² ${value}`,
      // On a subset of the points, so the header shows no χ² that could pass for the fit's.
      quick: "Quick pass",
      stages: {
        quick:
          "the quick pass, on a few points of each curve, a two-band run of a three-band fit, or the S step of a two-step fit",
        all: "on all points",
        final: "on all points, errors from the best curves",
        result: "the result",
      },
      drop: (value: string) => `χ² lowered by ${value}`,
      atIteration: (iteration: number) => `Iteration ${String(iteration)}`,
    },
    iterationLog: {
      title: (count: number) => `Iteration log (${String(count)})`,
      columns: {
        iteration: "Iteration",
        chi2: "χ²",
        delta: "Δχ²",
        time: "Time, s",
        moved: "Largest relative move",
      },
      begins: {
        all: "all points from here",
        final: "errors from the best curves from here",
        start: "another start",
        result: "the result",
      },
    },
    resultFailed: "The fit could not finish. Change the values, and try again.",
    // The API's fixed text for a fit that ends without a result.
    resultFailures: {
      "The start values do not fit the bounds.":
        "The start values do not fit the bounds.",
      "The model gave values that are not finite during the fit.":
        "The model gave values that are not finite during the fit.",
      "The fit encountered band parameters with no finite chemical potential.":
        "The fit encountered band parameters with no finite chemical potential. Check the band parameters and their bounds.",
      "The fit started from a zero band mass, which has no finite chemical potential.":
        "The start band mass is 0, which has no finite chemical potential. Start from a nonzero mass.",
      "The fit started from a Fermi energy outside the band selected by the mass sign, which has no finite chemical potential.":
        "At T = 0 the band has no carriers with the start values. Start from E_F above 0 for m > 0, or below 0 for m < 0.",
      "The fit started from a Fermi energy at or above the higher edge of two valence bands, which has no finite chemical potential.":
        "At T = 0 neither valence band has hole carriers with the start values. Start from E_F below the higher band edge, max(0, E_g).",
      "The chemical-potential balance could not be verified during the fit.":
        "The fit could not verify the chemical-potential balance to numerical precision.",
      "The fit reached its limit of function evaluations.":
        "The fit reached its limit of function evaluations.",
      "The sign of the start band mass does not match the sign of R_H.":
        "The sign of the start band mass does not match the sign of R_H. A positive mass is an electron band, with R_H below 0.",
    },
    failures: {
      fit_timeout: "The fit ran past its time limit, and has ended.",
      fit_process_died: "The fit stopped unexpectedly. Try again.",
      fit_queue_full: "Too many fits are running. Try again in a moment.",
      client_fit_limit:
        "You have too many fits running. Wait a moment, and try again.",
      invalid_fit: "The server refused this fit. Check the data and values.",
      rate_limited: "Too many fits in a short time. Try again in a moment.",
      network_error: "The connection was lost during the fit. Try again.",
      stream_ended: "The connection was lost during the fit. Try again.",
    },
    failureOther: "The fit failed on the server. Try again.",
    missingData: (symbols: string) => `Missing data: ${symbols}`,
    blockers: {
      noMode: "Choose a fit mode to run a fit.",
      interpolating: "Waiting for interpolated values.",
      notInterpolated: "No usable interpolated values for",
      noPointsInRange: "No points in the fit range for",
      startOutsideBounds: "A fit cannot start outside its bounds:",
      allHeld: "Every fitted parameter is held. Release one to fit.",
      unitInDoubt: (symbols: string) =>
        `Check the unit of ${symbols} first, or confirm under Data that the values are right.`,
    },
    rmse: "RMSE",
    degeneracySymbol: "N₁, N₂",
    // The DOS mass of all N₁ valleys of band 1, which the server derives from m₁ (TDD §15.5).
    dosMassSymbol: "m_DOS",
    dosMassMeaning: (valleys: string | null) =>
      `DOS mass of all ${valleys ?? "N₁"} equivalent valleys of band 1, N₁^(2/3)|m₁|, derived from m₁`,
    degeneracyMeaning: "band degeneracies",
    degeneracyOf: (band: 1 | 2) =>
      `band degeneracies ${band === 1 ? "N₁" : "N₂"}`,
    noRmse: "The RMSE appears here once measurements are loaded.",
    rmseNotFinite: "not finite",
    rmseFailed: "The RMSE could not be calculated for the current values.",
    rmseOutdated: "These are from the last curve, not from the current values.",
    noPointsInRange: "no points in the fit range, so no RMSE.",
    notInterpolated: "no usable interpolated values, so no RMSE.",
    zerosLeftOut:
      "points with a value of 0 are left out of the RMSE, as it is relative.",
    rmseUnits: { "uV/K": "µV/K" },
    issueSeverity: {
      disabled: "Not available",
      unreliable: "Unreliable",
      caution: "Caution",
    },
    issueMark: {
      disabled: "not available",
      unreliable: "unreliable",
      caution: "caution",
    },
    knownIssueOther: "A known error applies to this result.",
    knownIssueTexts: {
      "known_issue.collapsed_m_eff":
        "With m₂/m₁ near 0, the fit can be poorly conditioned. The data may not determine the band parameters separately, and results can differ between machines.",
      "known_issue.fermi_energy_in_gap":
        "The 0 K Fermi energy is in the DPB gap or at one of its edges. The transport data cannot determine where E_F is within this gap: with the other parameters fixed, every value in the gap gives the same S, ρ and R_H.",
      "known_issue.no_chemical_potential":
        "When E_F is at the band edge or outside the band, SPB has zero carrier density at T = 0 and cannot calculate a curve.",
      "known_issue.hall_dis_no_reference":
        "This fit fails on the desktop, and runs here with other bounds of G, so there is no desktop result to compare with.",
      "known_issue.dpb_ionized_acoustic_weight":
        "Signed-mass DPB weighs band 2 for ionized impurities with the acoustic-phonon mass law, B·N₂/N₁·m₁/m₂, and B's default bounds keep it near 1. Equal impurity scattering in both bands needs B = (m₂/m₁)². Widen B's bounds, or use explicit band configurations, to fit that weight. S-only fixes B at 1.",
      "known_issue.interpolation_extrapolates":
        "Interpolation made up points beyond the data, and they count in the RMSE and in a fit.",
      "known_issue.three_band_fermi_energy_in_gap":
        "The bands are of both types and the 0 K Fermi energy fills none of them. The transport data cannot determine where E_F is in this gap: with the other parameters fixed, every value in it gives the same S, ρ and R_H.",
      "known_issue.kane_parabolic_weight_unconfirmed":
        "The Kane band and the parabolic band are weighed by one constant b₂, as in DPB. This holds while the masses, E_K and the ratio of deformation potentials do not change with temperature. For p-PbSe, Chasapis et al. had to change the band ratio with temperature. A physicist has not confirmed the constant b₂.",
      "known_issue.kane_gap_below_bipolar_limit":
        "E_K is below 6 k_BT at the highest temperature. Carriers across the gap, which the model leaves out, may change S, ρ and R_H, most in lightly doped samples. The Kane band's Hall factor also passes 2 below about 4.5 k_BT: treat r_H above 2, and the density from R_H, as unreliable.",
      "known_issue.kane_parabolic_partner_band":
        "E_K is below 6 k_BT at the highest temperature. The parabolic band is of the other type and within 6 k_BT of the Kane band, so the model has carriers across a gap. If that band is the one across the Kane gap, it should be nonparabolic too, and S, ρ and R_H may be off, most in lightly doped samples.",
      "known_issue.kane_gap_fitted_below_bipolar_limit":
        "The fitted E_K is below 6 k_BT at the highest temperature. A free E_K here can stand in for a mass or gap that changes with temperature, so it may not be the real gap. The Kane band's Hall factor also passes 2 below about 4.5 k_BT: treat r_H above 2, and the density from R_H, as unreliable.",
      "known_issue.few_points_seebeck":
        "S has only one or two points. The fit can match them exactly, so they do not test the model and its uncertainties rest on them.",
      "known_issue.few_points_resistivity":
        "ρ has only one or two points. The fit can match them exactly, so they do not test the model and its uncertainties rest on them.",
      "known_issue.few_points_hall":
        "R_H has only one or two points. The fit can match them exactly, so they do not test the model and its uncertainties rest on them.",
      "known_issue.misses_trend_seebeck":
        "The model misses the temperature trend of S: χ² per point is above 2 and the misfit keeps one sign over long runs.",
      "known_issue.misses_trend_resistivity":
        "The model misses the temperature trend of ρ: χ² per point is above 2 and the misfit keeps one sign over long runs.",
      "known_issue.misses_trend_hall":
        "The model misses the temperature trend of R_H: χ² per point is above 2 and the misfit keeps one sign over long runs.",
      "known_issue.data_suggest_bipolar":
        "|R_H| falls more than twofold, |S| turns over, or S or R_H changes sign. One band at fixed doping cannot do this: carriers may be added across the gap or from dopants, which this model leaves out.",
      "known_issue.three_band_near_coincident_edges":
        "All three bands are of one type, with edges closer than the energy of the highest temperature. Their masses, weights and any amplitude can trade off almost freely, so the data may not set them separately.",
    },
    iterations: "Iterations",
    noIterations: "—",
    iterationLimit: (limit: number) => `limit ${String(limit)}`,
    rangeSummary: (minK: string, maxK: string) => `range ${minK}–${maxK} K`,
    limitedRangeSummary: (symbol: string, minK: string, maxK: string) =>
      `${symbol} only ${minK}–${maxK} K`,
    endNotes: {
      iterationLimit: (limit: number | null) =>
        limit === null
          ? "The fit reached its iteration limit before it converged, so these values are not a converged result."
          : `The fit reached its limit of ${String(limit)} iterations before it converged, so these values are not a converged result.`,
      stopped:
        "The fit was stopped, so these are its last values, not a converged result.",
      stoppedBest:
        "The fit was stopped, so these are the values with the lowest χ² so far in the stage it was in (in the quick pass, χ² on a few points; for three bands, possibly one of its two-band runs), not a converged result.",
      stoppedAtStart:
        "The fit was stopped before its first result, so these are the values it started from.",
      notDetermined:
        "The data do not determine every fitted parameter: they fit about as well along some direction near these values, or at another minimum, so they are not a unique result.",
      budgetReached:
        "The fit ran out of its time budget, so these are the best values it reached, not a converged result.",
      failed:
        "The fit failed, so these are not a fitted result: they are its start values or those of its last iteration.",
    },
    parameterTable: "Parameters in use",
    columns: { parameter: "Parameter", value: "Value", bounds: "Bounds" },
    valueUnits: { K: "K", eV: "eV", m_e: "mₑ" },
    boundsRange: (lower: string, upper: string) => `${lower} … ${upper}`,
    noBounds: "—",
    atBound: "at bound",
    atBoundNote:
      "A value at a bound may have been set by that bound, not by the data.",
    openResults: "Open results",
  },
  export: {
    data: "Data to file",
    parameters: "Parameters to file",
    graph: (graph: string) => `Download the data of ${graph}`,
    saveAsData: "Save as data",
    failed:
      "The file could not be made, as the server did not answer. Try again.",
    dataFile: "seeband-data.txt",
    parametersFile: "seeband-parameters.txt",
    graphFile: (graph: string) => `seeband-${graph}.txt`,
    header: {
      unknownVersion: "unknown",
      serverCore: (version: string) => `Export server core ${version}`,
      fitCore: (version: string) => `Fit core ${version}`,
      curveCore: (version: string) => `Curve core ${version}`,
      // The API's as it was when the file was made, which a server deployed since a fit changes.
      app: (app: string, api: string | null) =>
        api === null
          ? `SeeBand Web ${app}`
          : `SeeBand Web ${app}, API ${api} when exported`,
      date: (date: string) => `Exported ${date}`,
      demo: "Demo data: synthetic, made with the DPB model and noise. Not a measurement.",
      model: (model: string, mode: string) =>
        `Model ${model}, fit mode ${mode}`,
      scattering: (scattering: string) => `Scattering ${scattering}`,
      range: (minK: string, maxK: string) => `Fit range ${minK}-${maxK} K`,
      limitedRange: (quantity: string, minK: string, maxK: string) =>
        `Interpolated ${quantity} only over ${minK}-${maxK} K, where its data end`,
      degeneracies: (n1: string, n2: string) =>
        `Band degeneracies N1 = ${n1}, N2 = ${n2}`,
      fromConductivity:
        "rho is 1/sigma of the loaded conductivity data, so its RMSE compares the fit with 1/sigma",
      fit: (status: string, iterations: number | null) =>
        iterations === null
          ? `Fit ${status}`
          : `Fit ${status}, ${String(iterations)} iterations`,
      noFit: "No fit: the values are those on the screen",
      running: (iteration: number | null) =>
        iteration === null
          ? "A fit is running: no fitted curve yet"
          : `A fit is running, at iteration ${String(iteration)}: no fitted curve yet`,
      failed: "The fit failed: no fitted curve",
      issue: (severity: string, issue: string, id: string) =>
        `${severity}: ${issue} (${id})`,
    },
    columns: {
      temperature: "Temperature [K]",
      experimental: (quantity: string) => `Experimental ${quantity}`,
      experimentalFromSigma: (quantity: string) =>
        `Experimental ${quantity}, 1/sigma of the loaded conductivity`,
      interpolated: (quantity: string) => `Interpolated ${quantity}`,
      preFit: (quantity: string) => `Pre-fit ${quantity}`,
      fit: (quantity: string) => `Fit ${quantity}`,
      model: (quantity: string) =>
        `Model ${quantity}, current values, not fitted`,
      fromMeasurements: (quantity: string, interpolated: boolean) =>
        interpolated
          ? `Calculated from the interpolated measurements: ${quantity}`
          : `Calculated from the measurements: ${quantity}`,
    },
    // As the desktop names them, in SI units.
    quantities: {
      seebeck: "Seebeck coefficient [V/K]",
      resistivity: "electrical resistivity [Ohm*m]",
      hall: "Hall coefficient [m^3/C]",
    },
    // Each column of an additional graph. Any other keeps the API's name, which states its unit.
    curves: {
      electrical_conductivity_s_per_m: "Electrical conductivity [S/m]",
      thermal_conductivity_w_per_m_k:
        "Electronic thermal conductivity, without bipolar part [W/(m*K)]",
      lorenz_number_w_ohm_per_k2:
        "Lorenz number L, without bipolar part [W*Ohm/K^2]",
      lorenz_number_band_1_w_ohm_per_k2: "Lorenz number of band 1 [W*Ohm/K^2]",
      lorenz_number_band_2_w_ohm_per_k2: "Lorenz number of band 2 [W*Ohm/K^2]",
      lorenz_number_degenerate_limit_w_ohm_per_k2:
        "Degenerate limit of one band's Lorenz number [W*Ohm/K^2]",
      lorenz_number_nondegenerate_limit_w_ohm_per_k2:
        "Nondegenerate limit of one band's Lorenz number [W*Ohm/K^2]",
      thermal_conductivity_sommerfeld_w_per_m_k:
        "Electronic thermal conductivity with constant L0 [W/(m*K)]",
      thermal_conductivity_bipolar_w_per_m_k:
        "Bipolar thermal conductivity [W/(m*K)]",
      seebeck_v_per_k: "Total Seebeck coefficient [V/K]",
      seebeck_band_1_v_per_k: "Seebeck coefficient of band 1 [V/K]",
      seebeck_band_2_v_per_k: "Seebeck coefficient of band 2 [V/K]",
      carrier_concentration_band_1_per_cm3:
        "Carrier concentration of band 1, holes negative [1/cm^3]",
      carrier_concentration_band_2_per_cm3:
        "Carrier concentration of band 2, holes negative [1/cm^3]",
      power_factor_w_per_m_k2: "Power factor S^2/rho [W/(m*K^2)]",
      hall_mobility_cm2_per_v_s: "Hall mobility |R_H|/rho [cm^2/(V*s)]",
      weighted_mobility_snyder_cm2_per_v_s:
        "Weighted mobility, Snyder et al. 2020 eq. 1, one band, acoustic phonons [cm^2/(V*s)]",
    },
    // Curves of an energy, which the API gives in K, in the unit the screen shows them in.
    energyCurves: {
      chemical_potential_k: (unit: string) => `Chemical potential [${unit}]`,
    },
    parameterColumns: "Parameter\tValue\tStatus",
    parameterCsvColumns: "parameter,symbol,meaning,unit,value,status",
    parametersCsvFile: "seeband-parameters.csv",
    parameterFormats: {
      data: {
        label: "Text",
        text: "A line for each parameter, with its unit and status, as the desktop's file has them.",
      },
      csv: {
        label: "CSV, one table",
        text: "A row for each parameter, N1 and N2 included, for pandas or R.",
      },
    },
    parameter: (symbol: string, meaning: string, unit: string) =>
      unit === ""
        ? `${symbol} (${meaning})`
        : `${symbol} (${meaning}) [${unit}]`,
    status: {
      found: {
        estimated: "estimated",
        at_bound: "at bound",
        not_determined: "not determined by the data",
        weakly_identified: "weakly determined by the data",
        did_not_move: "did not move from its start",
        not_assessed: "not assessed",
      },
      fixed: "fixed",
      held: "held at its value",
      free: "not fitted yet",
      freeAfterFailure: "not fitted: the fit failed",
    },
    uncertaintyNote:
      "The uncertainty of the values is not assessed. Estimated means only that the fit gave no sign of a problem with a value, not that the data determine it.",
    // What a run used, so that it can be made again.
    run: {
      demo: "demo data",
      file: (name: string) => `file "${name}"`,
      temperature: "T",
      conductivity: "σ",
      column: (role: string, column: number, unit: string, from: string) =>
        `${role} in column ${String(column)}, in ${unit} (${from})`,
      unitNotNamed: "a unit not named",
      sourceUnknown: "where the unit came from is not known",
      unitSource: {
        chosen: "chosen by the user",
        header: "named in the file's header",
        default: "SI, as nothing named a unit",
      },
      input: (quantity: string, source: string, columns: string) =>
        columns === ""
          ? `Input ${quantity}: ${source}`
          : `Input ${quantity}: ${source}; ${columns}`,
      doubt: (quantity: string, message: string, confirmed: boolean) =>
        confirmed
          ? `Unit in doubt for ${quantity}, and the user confirmed the values: ${message}`
          : `Unit in doubt for ${quantity}, not confirmed: ${message}`,
      interpolationOn: "Interpolation on",
      interpolationOff: "Interpolation off",
      interpolationFailed: (quantities: string) =>
        `Interpolation failed for ${quantities}, so a fit cannot use their data until it works or is turned off`,
      signFlipped: (quantity: string) =>
        `${quantity}: values negated by the user; file unchanged`,
      points: (quantity: string, points: number, inRange: number | null) =>
        inRange === null
          ? `${quantity}: ${String(points)} measured points`
          : `${quantity}: ${String(points)} measured points, ${String(inRange)} within the fit range`,
      values: (values: string) => `Values in use: ${values}`,
      fromNet: (minK: string, maxK: string) =>
        `the neural net's guess from its net for ${minK}-${maxK} K where it gave a value, else the fit screen`,
      fromNumerical:
        "the start estimated from the data (carrier type from S, a quick fit on a few points) where it gave a value, else the fit screen",
      fromScreen: "the values on the fit screen",
      start: (source: string, values: string) =>
        `Start values, from ${source}: ${values}`,
      bound: (symbol: string, lower: string, upper: string, custom: boolean) =>
        `${symbol} ${lower} to ${upper}${custom ? " (set by the user)" : ""}`,
      bounds: (bounds: string) => `Bounds: ${bounds}`,
      accepted: (valleys: boolean) =>
        `Accepted by the user before the fit: these bounds${valleys ? " and the valley multiplicities N₁ and N₂" : ""}. This records what the fit assumes, not that the model describes the sample`,
      held: (symbols: string) => `Held at their values: ${symbols}`,
      rmse: (quantity: string, value: string, unit: string, fitted: boolean) =>
        `RMSE ${quantity} of the ${fitted ? "fitted curve" : "curve of the values in use"}: ${value} ${unit}`,
      notFinite: "not finite",
      rmseFailed:
        "RMSE not given: the server could not calculate the curve for it when this file was made",
      summary: (
        symbol: string,
        unit: string,
        temperature: string | null,
        doubt: "open" | "confirmed" | null,
      ) =>
        `${symbol} in ${unit}` +
        (temperature === null ? "" : `, T in ${temperature}`) +
        (doubt === null
          ? ""
          : doubt === "open"
            ? ", unit in doubt"
            : ", unit in doubt, confirmed"),
    },
    // A unit as a file writes it, plain text.
    units: {
      m_e: "m_e",
      K: "K",
      eV: "eV",
      dimensionless: "",
      unknown: "unit not known",
      "S/(m K)": "S/(m·K)",
    },
    quantityUnits: { seebeck: "V/K", resistivity: "Ohm*m", hall: "m^3/C" },
    dialogText:
      "Every file starts with lines on the fit and its known issues. Values are in SI, with a decimal point.",
    parametersDialogText:
      "Every file starts with lines on the fit and its known issues. Values are as the screen shows them, with a decimal point.",
    format: "Format",
    full: "Full summary",
    fullHint: {
      data: "Always: how the fit ended, its cautions, the parameters, the measured data and the model curve. Full summary adds versions, inputs, bounds, start values, diagnostics and every graph against T.",
      parameters:
        "Always: the model, how the fit ended, RMSE, cautions and the parameters. Full summary adds versions, inputs, bounds, start values and diagnostics.",
    },
    download: "Download",
    close: "Close",
    formats: {
      data: {
        label: "Text",
        text: "Pairs of temperature and value columns for each quantity, for a spreadsheet or Origin.",
      },
      csv: {
        label: "CSV, one table",
        text: "A row for each point, with its quantity, curve and unit, for pandas or R.",
      },
      zip: {
        label: "ZIP, a file each",
        text: "Always the full summary: plain tables of the data, curves, parameters and every graph, Pisarenko and Jonker too, and the session file, which holds the full text of each data file. The app loads the data and curves again.",
      },
    },
    csvFile: "seeband-data.csv",
    zipFile: "seeband-export.zip",
    sessionFile: "seeband-session.json",
    session: "Session to file",
    sessionHint:
      "The data, with the full text of each file, the settings and the last fit, to load back later with Open session. Share it only as you would the files. Nothing is kept on the server.",
    csvColumns: "quantity,curve,temperature_k,value,unit",
    // Names the app's parser reads, so that a file of them loads again.
    readable: {
      temperature: "T [K]",
      seebeck: "S [V/K]",
      resistivity: "rho [Ohm*m]",
      hall: "R_H [m^3/C]",
    },
    zip: {
      metadata: "metadata.txt",
      parameters: "parameters.txt",
      data: (quantity: string, interpolated: boolean) =>
        interpolated
          ? `data/${quantity}-interpolated.txt`
          : `data/${quantity}.txt`,
      preFit: "curves/pre-fit.txt",
      fit: "curves/fit.txt",
      graph: (kind: string) => `graphs/${kind}.txt`,
      missing: (file: string) =>
        `Not in this ZIP: ${file}, as its curve could not be asked for`,
      drawn: (tab: string) => `graphs/${tab}.csv`,
      notDrawn: (file: string) =>
        `Not in this ZIP: ${file}, as its chart has nothing to draw for this model, fit mode or data`,
    },
  },
  report: {
    button: "Report (PDF)",
    preparing: "Preparing…",
    failed: "The report could not be prepared. Try again.",
    title: "SeeBand Web report",
    made: (date: string, app: string, api: string | null) =>
      api === null
        ? `Made ${date} with SeeBand Web ${app}`
        : `Made ${date} with SeeBand Web ${app}, API ${api}`,
    data: "Data",
    run: "How the run was made",
    file: (
      symbol: string,
      name: string,
      points: number,
      minK: number,
      maxK: number,
    ) =>
      `${symbol}: ${name}, ${String(points)} points, ${String(minK)}–${String(maxK)} K`,
    charts: "Charts",
    chartAlt: (title: string) => `Chart: ${title}`,
    notDrawn: (reason: string, detail: string) =>
      `not drawn. ${reason}: ${detail}`,
    waiting: "The report waits for the curves.",
    preparingStatus: "Preparing the report's charts…",
    legend: (labels: readonly string[]) => labels.join(" · "),
  },
  results: {
    pageTitle: "Results",
    title: "Results",
    noFit: "No fit for the current values. Run one on the model fit page.",
    noValue: "—",
    summary: (parts: readonly string[]) => parts.join(" · "),
    modeLabel: (symbols: readonly string[]) => symbols.join(" + "),
    issue: (severity: string, issue: string) => `${severity}: ${issue}`,
    running: "A fit is running. Its results appear here once it ends.",
    noValues: "The last fit gave no values. The model fit page says why.",
    toFit: "Run a fit",
    model: "Model",
    scattering: "Scattering",
    rmse: (symbol: string) => `RMSE ${symbol}`,
    inRange: "in the fit range",
    noRmse: "needs measurements",
    rmseCalculating: "calculating…",
    rmseFailed: "could not be calculated",
    iterations: "Iterations",
    parametersTitle: "Fit parameters",
    temperatureInformation: {
      title: "Which temperatures set each parameter",
      note: "How much each standard error would grow without the points of one temperature range, shaded from ×1,25; ∞ where the rest cannot set it. Local, from this fit: not a measure of how well the model fits.",
      parameter: "Parameter",
      range: (lower: string, upper: string) => `${lower}–${upper} K`,
      points: (count: number) => `${String(count)} points`,
      lost: "∞",
      share: "Share of information",
      missing: (names: string) =>
        `Not in the table, held where they are: ${names}.`,
      percent: (value: number) => `${String(value)} %`,
    },
    parametersSubtitle:
      "The values in use, with what they mean and how they were found",
    parameterTable: "Fit parameters",
    columns: {
      parameter: "Parameter",
      meaning: "Meaning",
      value: "Value",
      bounds: "Bounds",
      status: "Status",
    },
    status: {
      // How the fit found it. None of these says that a value is right.
      found: {
        estimated: "estimated",
        at_bound: "at bound",
        not_determined: "not determined by the data",
        weakly_identified: "weakly determined by the data",
        did_not_move: "did not move from its start",
        not_assessed: "not assessed",
      },
      free: "not fitted yet",
      freeAfterFailure: "not fitted: the fit failed",
      derived: "derived, not fitted",
      fixed: "fixed",
      held: "held",
      needs: (symbols: string) => `needs ${symbols}`,
    },
    uncertaintyNote:
      "The uncertainty of the values is not assessed. “Estimated” means only that the fit gave no sign of a problem with a value, not that the data determine it.",
    engineUncertaintyNote:
      "± is one local standard error, conditional on the model, the stated errors and any held or bound parameters. Where solutions disagree, the range across them is shown instead, since one standard error would understate it. Neither is a confidence interval. A grid window is the range of grid values within Δχ² ≤ 4·max(1, χ²/ν) of the best.",
    engineTwoStepList: (symbols: readonly string[]) =>
      symbols.length > 1
        ? `${symbols.slice(0, -1).join(", ")} and ${symbols.at(-1) ?? ""}`
        : (symbols[0] ?? ""),
    engineTwoStepNote: (
      symbols: string,
      count: number,
      bands: number,
      weights: "alike" | "started" | "held",
    ) => {
      const how =
        bands < 2
          ? ""
          : {
              alike: ", assuming every band scatters alike",
              started: ", with the bands' channel factors as started",
              held: ", with the held weights kept and the others alike",
            }[weights];
      return count === 1
        ? `${symbols} comes from S alone${how}; the other values and their ± take it as fixed.`
        : `${symbols} come from S alone${how}; the other values and their ± take them as fixed.`;
    },
    engineTwoStepBands: "The band parameters",
    engineIncompleteNote:
      "The time budget left some starts or minima unrefined, so a better solution may exist, and no value is shown as better than weakly determined.",
    // What the shared fit engine reports: the quality of the fit and the other solutions it found.
    engine: {
      uncertaintyColumn: "± or range",
      uncertaintyAbout: "What ± means",
      differs: "differs between solutions",
      reducedChi2: "χ²/dof",
      chi2Detail: (chi2: string, dof: number, reading: string) =>
        `χ² ${chi2} on ${String(dof)} degrees of freedom. ${reading}`,
      chi2VerifiedDetail: (
        chi2: string,
        dof: number,
        errors: string,
        reading: string,
      ) =>
        `χ² ${chi2} on ${String(dof)} degrees of freedom, under the documented errors (${errors}). The fit minimised its own step objectives, not this χ². ${reading}`,
      chi2VerifiedNoDof: (chi2: string, errors: string) =>
        `χ² ${chi2} under the documented errors (${errors}), with no degrees of freedom left. The fit minimised its own step objectives, not this χ².`,
      chi2AboveVerified:
        "Well above 1: the residuals are larger than the stated errors, so the model or those errors do not describe these data, or the fit stopped away from this χ²'s minimum.",
      quantityError: (percent: string, quantity: string) =>
        `${percent} % ${quantity}`,
      quantitySymbols: {
        seebeck: "S",
        resistivity: "ρ",
        hall: "R_H",
      } as Record<string, string>,
      leftOut: (quantities: string) =>
        `${quantities} measured as 0 at every point, not counted.`,
      noDof: (chi2: string) => `χ² ${chi2}, with no degrees of freedom left.`,
      chi2Below:
        "Well below 1: the residuals are smaller than the stated errors, which are typical spreads, not this sample's noise.",
      chi2Near:
        "Residuals are about the size of the stated errors. This alone does not test the model; see the residual runs.",
      chi2Above:
        "Well above 1: the residuals are larger than the stated errors, so the model or those errors do not describe these data.",
      span: (low: string, high: string) => `${low} to ${high}`,
      gridRange: (
        low: string,
        high: string,
        lowOpen: boolean,
        highOpen: boolean,
      ) =>
        `${lowOpen ? "≤ " : ""}${low} … ${highOpen ? "≥ " : ""}${high} (grid window)`,
      plusMinus: (error: string) => `± ${error}`,
      atMost: (value: string) => `≤ ${value}`,
      atLeast: (value: string) => `≥ ${value}`,
      title: "Other solutions",
      subtitle: (deltaChi2: string) =>
        `Minima the search found within Δχ² = ${deltaChi2} of the best, which χ² alone does not rule out.`,
      table: "The best solution and the others",
      parameter: "Parameter",
      best: "Best",
      solution: (n: number) => `Solution ${String(n)}`,
      chi2Of: (chi2: string) => `χ² ${chi2}`,
      deltaChi2Of: (delta: string) => `Δχ² ${delta}`,
      statuses: {
        refined: "refined",
        stalled: "stalled",
        cut_short: "cut short",
        not_refined: "not refined",
        exact_twin: "exact twin · same curves",
      },
      fromYourStart: "from your start",
      twinOfBest: "twin of Best",
      fromLhs: (n: number, of: number) => `start ${String(n)} of ${String(of)}`,
      varies: (count: number, symbols: string) =>
        `${String(count)} other ${count === 1 ? "solution is" : "solutions are"} within Δχ² of the best. ${symbols} differ between them, so the data do not determine these values.`,
      agree: (count: number) =>
        `${String(count)} other ${count === 1 ? "solution is" : "solutions are"} within Δχ² of the best, and each fitted value differs from the best by less than twice its standard error, or by less than 10 % where none is known.`,
      none: (deltaChi2: string, refined: number) =>
        `No other solution within Δχ² = ${deltaChi2} of the best among ${String(refined)} refined starts. The search found none, which does not show that none exists.`,
      incomplete:
        "The time budget left some starts or minima unrefined, so a better solution may exist, and no value is shown as better than weakly determined.",
      legendVaries: "shaded row",
      legendVariesText:
        "differs from the best by more than twice its standard error, or by more than 10 % where none is known",
      exactTwinNote:
        "An exact twin has the same curves, with two bands of one type swapping their valley counts. The data cannot say which band has more valleys, and the twin may lie outside the bounds.",
      cutShortNote:
        "A solution cut short or stalled stopped before it converged, so refining it further could lower its χ².",
      notRefinedNote:
        "A solution that is not refined was found by the first pass and checked on every point. Refining it could only lower its χ².",
      search: "Search",
      searchGrid: (
        points: number,
        refined: number,
        elapsed: string,
        band: number,
      ) =>
        `Grid of ${String(points)} band ${String(band)} layouts, ${String(refined)} best refined, ${elapsed} s`,
      searchGrids: (points: number, refined: number, elapsed: string) =>
        `Grids of ${String(points)} band layouts, ${String(refined)} best refined, ${elapsed} s`,
      noneGrid: (kept: boolean, band: number, offset: string) =>
        kept
          ? `Other band ${String(band)} layouts with a χ² as good are the ± range of ${offset} and m₂/m₁.`
          : `Band ${String(band)} is not needed, so no layout of it is reported.`,
      noneGrids: (
        searched: readonly [number, number],
        kept: readonly number[],
        settled: boolean,
      ) =>
        !settled
          ? `Bands ${String(searched[0])} and ${String(searched[1])} moved each other between grids, so no layout of them is reported.`
          : kept.length === 2
            ? "Other layouts with a χ² as good are the ± ranges of Δ and mᵢ/m₁."
            : kept.length === 1
              ? `Other band ${String(kept[0])} layouts with a χ² as good are the ± range of its Δ and mass ratio.`
              : `Bands ${String(searched[0])} and ${String(searched[1])} are not needed, so no layout of them is reported.`,
      searchText: (
        refined: number,
        requested: number,
        elapsed: string,
        budget: string,
        seed: number,
      ) =>
        `${String(refined)} of ${String(requested)} starts refined, ${elapsed} s of the ${budget} s budget, seed ${String(seed)}`,
      errors: "Errors per point",
      relativeErrors: (parts: readonly string[], fromModel: boolean) =>
        `${parts.join(", ")}, ${fromModel ? "of the model curve" : "of the measured values"}, each with an absolute floor`,
      absoluteErrors: (symbols: readonly string[]) =>
        `stated absolute errors for ${symbols.join(", ")}`,
      chi2PerQuantity: "χ²/n per quantity",
      chi2Points: (symbol: string, chi2: string, points: number) =>
        `${symbol} ${chi2}/${String(points)}`,
      runs: "Residual sign runs",
      runsOf: (symbol: string, runs: number, expected: string) =>
        `${symbol} ${String(runs)} (${expected} expected)`,
      noRuns: (symbol: string) => `${symbol} not tested`,
    },
    notes: "Notes",
    graphs: {
      title: "Additional graphs",
      subtitle: "From the values in use, for the fit mode and scattering",
    },
    log: {
      title: "Fit log",
      subtitle: "The solver runs of this fit, in their order",
      start: "Start values",
      fromNet: (minK: string, maxK: string) =>
        `The neural net's guess, from its net for ${minK}–${maxK} K`,
      fromNumerical: "Start estimated from the data",
      fromValues: "The values on the fit screen",
      stage: (symbol: string) => `Fit to ${symbol}`,
      nestedFar: (band: number) => `Band ${String(band)} far away`,
      nestedFarText: "One band fitted alone",
      nestedGrid: (points: number, band: number) =>
        `Grid of ${String(points)} band ${String(band)} layouts`,
      nestedGridText: (offset: string) =>
        `${offset} and m₂/m₁ held at each, the rest fitted from S, then from all data`,
      nestedRefined: (count: number) =>
        `${String(count)} best ${count === 1 ? "minimum" : "minima"} refined`,
      nestedRefinedText: (offset: string) =>
        `${offset} and m₂/m₁ free, from the grid cell on to the next where the minimum lies past it`,
      nestedChosen: (symbols: string) => `Chosen by χ² of ${symbols}`,
      nestedKept: (band: number) =>
        `Band ${String(band)} lowers χ² enough to be kept`,
      nestedNotNeeded: (band: number) =>
        `Band ${String(band)} not needed: it does not lower χ² enough`,
      nestedFarBoth: (searched: readonly [number, number]) =>
        `Bands ${String(searched[0])} and ${String(searched[1])} far away`,
      nestedGrids: (points: number) =>
        `Grids of ${String(points)} band layouts`,
      nestedGridsText:
        "One band at a time: its Δ and mᵢ/m₁ held at each point, the rest fitted from S, then from all data",
      nestedRefinedBoth:
        "Δ and mᵢ/m₁ free, from the grid cell on to the next where the minimum lies past it",
      nestedKeptBands: (
        searched: readonly [number, number],
        kept: readonly number[],
      ) =>
        kept.length === 2
          ? `Bands ${String(searched[0])} and ${String(searched[1])} lower χ² enough to be kept`
          : kept.length === 1
            ? `Band ${String(kept[0])} kept; band ${String(searched.find((band) => band !== kept[0]) ?? searched[1])} not needed`
            : `Bands ${String(searched[0])} and ${String(searched[1])} not needed: one band is enough`,
      nestedUnsettled: (searched: readonly [number, number]) =>
        `Bands ${String(searched[0])} and ${String(searched[1])} kept, but they moved each other between grids: their places are not settled`,
      finds: (symbols: string) => `Finds ${symbols}`,
      joint: (symbols: string) => `Fit to ${symbols} together`,
      search: (starts: number) =>
        `From these values and ${String(starts)} spread starts, the shared engine refines each and keeps the lowest χ²`,
      findsEach: (symbols: string, iterations: number) =>
        `Finds ${symbols}, in each of ${String(iterations)} ${iterations === 1 ? "iteration" : "iterations"}`,
      converged: "Stopped by its rule",
      convergedText: "The fit met its stop rule.",
      done: "Done",
      singlePass: "One pass: this fit mode does not iterate.",
      limit: "Iteration limit",
      limitText: (limit: number) =>
        `The fit reached its limit of ${String(limit)} iterations before every parameter settled.`,
      stopped: "Stopped",
      stoppedText: "Stopped by the user.",
      stoppedAt: (iteration: number) =>
        `Stopped by the user after iteration ${String(iteration)}.`,
    },
  },
  notFound: {
    pageTitle: "Page not found",
    title: "Page not found",
    text: "This page does not exist.",
    action: "Go to the model fit",
  },
  error: {
    pageTitle: "Something went wrong",
    title: "Something went wrong",
    text: "The page stopped working. Reloading it clears the data in this tab.",
    action: "Reload the page",
  },
} as const;
