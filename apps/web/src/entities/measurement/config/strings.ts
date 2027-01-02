export const MEASUREMENT_STRINGS = {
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
    removeFileOf: (title: string) => `Remove ${title} file`,
    temperatureUnitOf: (title: string) => `Temperature unit, ${title}`,
    quantityUnitOf: (title: string) => `${title} unit`,
    slotSummary: (points: number, low: string, high: string) =>
      `${String(points)} points · ${low}–${high} K`,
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
      decimal_comma:
        "Commas here may separate columns or decimals. Separate the columns with ; or a tab.",
      mixed_decimals:
        "Numbers here have both commas and points. Use one of them for decimals, and none for thousands.",
      thousands_comma:
        "Commas here may mark thousands or decimals. Use a decimal point, and no comma for thousands.",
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
} as const;
