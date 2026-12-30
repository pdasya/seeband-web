import {
  coreToDisplay,
  fillsByLevel,
  FIT_MODEL_STRINGS,
  heldForFit,
  offsetSlope,
  parameterSymbol,
  parameterValues,
  searchedBand,
  searchedBands,
  type Selection,
  visibleParameters,
} from "@entities/fit-model";
import {
  type EnergyDisplay,
  fitAlgorithm,
  type FitState,
  foundStatus,
  hasFittedValues,
  quantityCurve,
  type ResultIssue,
  SESSION_STRINGS,
  type SessionState,
} from "@entities/session";
import type { Quantity, Schema } from "@shared/api";

// The parameters a nested fit places on its grids (DPB, TPB, KPB).
const GRID_CHOSEN = new Set([
  "band_offset_k",
  "mass_ratio",
  "b2.edge_offset_k",
  "b2.mass_ratio",
  "b3.edge_offset_k",
  "b3.mass_ratio",
]);
import type { LimitedRange } from "@entities/measurement";
import { SHARED_STRINGS } from "@shared/config";

const { export: text, fit: fitText } = SESSION_STRINGS;

export interface ExportColumn {
  legend: string;
  values: readonly (number | null)[];
}

/** A decimal point and full precision for programs; nothing for a non-finite value. */
export const numberText = (value: number | null): string =>
  value === null || !Number.isFinite(value) ? "" : String(value);

/**
 * As the desktop's `save_data`: tab-separated, a heading line, empty fields past a short column.
 */
export const table = (columns: readonly ExportColumn[]): string => {
  const rows = Math.max(0, ...columns.map(({ values }) => values.length));
  const lines = [columns.map(({ legend }) => legend).join("\t")];
  for (let row = 0; row < rows; row += 1) {
    lines.push(
      columns
        .map(({ values }) =>
          row < values.length ? numberText(values[row] ?? null) : "",
        )
        .join("\t"),
    );
  }

  return `${lines.join("\n")}\n`;
};

export const commented = (lines: readonly string[]): string =>
  lines.map((line) => `# ${line}\n`).join("");

export interface ExportContext {
  appVersion: string;
  apiVersion: string | null;
  serverCoreVersion?: string | null;
  curveCoreVersions?: readonly (string | undefined)[];
  date: string;
  modelId: string;
  modeLabel: string;
  selection: Selection;
  degeneracy: boolean;
  fit: FitState;
  demo: boolean;
  issues: readonly ResultIssue[];
  limitedRanges?: readonly LimitedRange[];
  /** Whether ρ is 1/σ of a σ file, as its points and RMSE are then not what was loaded. */
  fromConductivity?: boolean;
  run?: readonly string[];
  rmse?: readonly string[];
  interpolation?: readonly string[];
}

const fitLine = (fit: FitState): string => {
  switch (fit.status) {
    case "done":
      return text.header.fit(fit.result.status, fit.result.iterations ?? null);
    case "stopped":
      return text.header.fit("stopped", fit.iteration);
    case "waiting":
      return text.header.running(null);
    case "running":
      return text.header.running(fit.iteration);
    case "failed":
      return text.header.failed;
    default:
      return text.header.noFit;
  }
};

/** Source versions stay distinct: a newly deployed server does not relabel an old fit. */
export const coreVersionLines = (
  serverVersion: string | null | undefined,
  fit: FitState,
  curveVersions: readonly (string | undefined)[] = [],
): string[] => [
  text.header.serverCore(serverVersion ?? text.header.unknownVersion),
  ...(fit.status === "done"
    ? [
        text.header.fitCore(
          fit.result.core_version ?? text.header.unknownVersion,
        ),
      ]
    : fit.status === "stopped"
      ? [text.header.fitCore(text.header.unknownVersion)]
      : []),
  ...[
    ...new Set(
      curveVersions.map((version) => version ?? text.header.unknownVersion),
    ),
  ].map(text.header.curveCore),
];

const nestedQualifier = (fit: FitState): string[] => {
  if (fit.status !== "done") {
    return [];
  }
  const engine = fit.result.diagnostics?.engine;
  const nested = engine?.nested;

  if (engine == null || nested == null) {
    return [];
  }
  const symbols = "hall" in engine.errors ? "S and R_H" : "S";

  return [
    (nested.bands ?? 2) === 3
      ? fitText.algorithm.bandsFromGrids({
          points: nested.points,
          searched: searchedBands(nested),
          kept: nested.bands_kept ?? [],
          settled: nested.settled !== false,
          symbols,
        })
      : nested.search === "net"
        ? fitText.algorithm.bandsFromNet(
            nested.proposals ?? 0,
            nested.band_2_kept,
            symbols,
            searchedBand(nested),
          )
        : fitText.algorithm.bandsFromGrid(
            nested.points,
            nested.band_2_kept,
            symbols,
            searchedBand(nested),
          ),
  ];
};

const seebeckQualifier = (fit: FitState): string[] => {
  if (fit.status !== "done") {
    return [];
  }
  const engine = fit.result.diagnostics?.engine;
  const from = engine?.band_parameters_from;

  if (engine == null || (from !== "seebeck" && from !== "nested")) {
    return [];
  }

  return [
    fitText.algorithm.bandsFromSeebeck(
      // A nested fit chose the band offsets and mass ratios on its grids, not from S alone.
      (engine.conditional_on ?? [])
        .filter((name) => from !== "nested" || !GRID_CHOSEN.has(name))
        .join(", "),
    ),
  ];
};

/** Every file keeps these, including that physical adequacy is not assessed. */
const fitQualifiers = (context: ExportContext): string[] => [
  ...nestedQualifier(context.fit),
  ...seebeckQualifier(context.fit),
  ...(context.fit.status === "done" && context.fit.result.diagnostics != null
    ? [
        fitText.diagnostics.termination(
          context.fit.result.diagnostics.termination,
        ),
        fitText.diagnostics.notAssessed,
      ]
    : []),
];

const dpbIdentity = (selection: Selection): string[] => {
  const { parameterization, bandConfiguration = "vb_cb" } = selection;
  const { netElectronDensityPerM3: density } = selection;

  if (parameterization === undefined) {
    return [];
  }

  if (parameterization !== "explicit_density_v1") {
    return [
      FIT_MODEL_STRINGS.explicitDpb.levelIdentity(
        parameterization,
        bandConfiguration,
        selection.carrierType,
      ),
    ];
  }

  return density === undefined
    ? []
    : [FIT_MODEL_STRINGS.explicitDpb.identity(bandConfiguration, density)];
};

const slopeIdentity = (selection: Selection): string[] => {
  const slope = offsetSlope(selection);

  return slope === 0
    ? []
    : [FIT_MODEL_STRINGS.explicitDpb.slopeIdentity(numberText(slope))];
};

const identityLines = ({ selection }: ExportContext): string[] =>
  selection.model === "dpb"
    ? [
        ...dpbIdentity(selection),
        ...slopeIdentity(selection),
        ...(selection.legacySource
          ? [
              FIT_MODEL_STRINGS.explicitDpb.legacyResult,
              legacyProvenance(selection.legacySource),
            ]
          : []),
      ]
    : [];

/** The scattering, temperature ranges and data origin, as both headers state them. */
const dataLines = (context: ExportContext): string[] => {
  const { selection } = context;

  return [
    ...(selection.scattering === null
      ? []
      : [text.header.scattering(selection.scattering)]),
    ...(selection.minTemperatureK === null || selection.maxTemperatureK === null
      ? []
      : [
          text.header.range(
            numberText(selection.minTemperatureK),
            numberText(selection.maxTemperatureK),
          ),
        ]),
    ...(context.limitedRanges ?? []).map(({ quantity, minK, maxK }) =>
      text.header.limitedRange(
        SHARED_STRINGS.data.quantities[quantity].symbol,
        numberText(minK),
        numberText(maxK),
      ),
    ),
    ...(context.fromConductivity === true
      ? [text.header.fromConductivity]
      : []),
  ];
};

const degeneracyLines = ({ degeneracy, selection }: ExportContext): string[] =>
  degeneracy
    ? [
        text.header.degeneracies(
          numberText(selection.band1Degeneracy),
          numberText(selection.band2Degeneracy),
        ),
      ]
    : [];

const provenanceLines = ({ fit, selection }: ExportContext): string[] =>
  fit.status === "idle"
    ? []
    : [
        fitText.algorithm.provenance(
          fit.status === "done"
            ? (fit.result.algorithm ?? fitText.algorithm.unknown)
            : fitAlgorithm(selection),
        ),
      ];

const issueLines = (context: ExportContext): string[] =>
  context.issues.map(({ id, severity, text: issue }) =>
    text.header.issue(fitText.issueSeverity[severity], issue, id),
  );

export const exportHeader = (context: ExportContext): string[] => [
  text.header.app(context.appVersion, context.apiVersion),
  ...coreVersionLines(
    context.serverCoreVersion,
    context.fit,
    context.curveCoreVersions,
  ),
  text.header.date(context.date),
  ...identityLines(context),
  ...(context.demo ? [text.header.demo] : []),
  text.header.model(context.modelId.toUpperCase(), context.modeLabel),
  ...dataLines(context),
  ...degeneracyLines(context),
  fitLine(context.fit),
  ...provenanceLines(context),
  ...fitQualifiers(context),
  ...(context.fit.status === "done" && context.fit.result.diagnostics != null
    ? [JSON.stringify(context.fit.result.diagnostics)]
    : []),
  ...(context.run ?? []),
  ...issueLines(context),
];

export const exportShortHeader = (context: ExportContext): string[] => [
  text.header.app(context.appVersion, context.apiVersion),
  text.header.date(context.date),
  ...(context.selection.model === "dpb" && context.selection.legacySource
    ? [FIT_MODEL_STRINGS.explicitDpb.legacyResult]
    : []),
  ...(context.demo ? [text.header.demo] : []),
  text.header.model(context.modelId.toUpperCase(), context.modeLabel),
  ...dataLines(context),
  ...(context.interpolation ?? []),
  fitLine(context.fit),
  ...fitQualifiers(context),
  ...(context.rmse ?? []),
  ...issueLines(context),
];

const pair = (
  legend: string,
  temperatureK: readonly number[],
  values: readonly (number | null)[] | undefined,
): ExportColumn[] =>
  values === undefined
    ? []
    : [
        { legend: text.columns.temperature, values: temperatureK },
        { legend, values },
      ];

/** Not while values for another range are on their way, as the session treats them then. */
const inUse = (interpolation: SessionState["interpolation"]): boolean =>
  interpolation.enabled && !interpolation.loading;

export const dataFile = ({
  header,
  mode,
  session,
  preFit,
  fitted,
  extra = [],
}: {
  header: readonly string[];
  mode: Schema<"FitModeResponse">;
  session: Pick<SessionState, "data" | "interpolation">;
  preFit: Schema<"CalcResponse"> | null;
  fitted: Schema<"CalcResponse"> | null;
  extra?: readonly ExportColumn[] | undefined;
}): string => {
  const columns = mode.quantities.flatMap((quantity) => {
    const name = text.quantities[quantity];
    const curve = quantityCurve(quantity);
    const measured = session.data[quantity]?.measurement;
    const interpolated = inUse(session.interpolation)
      ? session.interpolation.values[quantity]
      : undefined;

    return [
      ...(measured === undefined
        ? []
        : pair(
            measured.loaded_as === "conductivity"
              ? text.columns.experimentalFromSigma(name)
              : text.columns.experimental(name),
            measured.temperature_k,
            measured.values,
          )),
      ...(interpolated === undefined
        ? []
        : pair(
            text.columns.interpolated(name),
            interpolated.temperature_k,
            interpolated.values,
          )),
      ...(preFit === null
        ? []
        : pair(
            text.columns.preFit(name),
            preFit.temperature_k,
            preFit.curves[curve],
          )),
      ...(fitted === null
        ? []
        : pair(
            text.columns.fit(name),
            fitted.temperature_k,
            fitted.curves[curve],
          )),
    ];
  });

  return commented(header) + table([...columns, ...extra]);
};

export interface CurveInUse {
  result: Schema<"CalcResponse"> | null;
  fitted: boolean;
}

export const shortDataFile = ({
  header,
  mode,
  session,
  curve,
  parameters,
}: {
  header: readonly string[];
  mode: Schema<"FitModeResponse">;
  session: Pick<SessionState, "data">;
  curve: CurveInUse;
  parameters: ParametersOfFile;
}): string => {
  const { result, fitted } = curve;
  const columns = mode.quantities.flatMap((quantity) => {
    const name = text.quantities[quantity];
    const measured = session.data[quantity]?.measurement;

    return [
      ...(measured === undefined
        ? []
        : pair(
            measured.loaded_as === "conductivity"
              ? text.columns.experimentalFromSigma(name)
              : text.columns.experimental(name),
            measured.temperature_k,
            measured.values,
          )),
      ...(result === null
        ? []
        : pair(
            fitted ? text.columns.fit(name) : text.columns.model(name),
            result.temperature_k,
            result.curves[quantityCurve(quantity)],
          )),
    ];
  });

  return headerWithParameters(header, mode, parameters) + table(columns);
};

export const shortCsvFile = ({
  header,
  mode,
  session,
  curve,
  parameters,
}: {
  header: readonly string[];
  mode: Schema<"FitModeResponse">;
  session: Pick<SessionState, "data">;
  curve: CurveInUse;
  parameters: ParametersOfFile;
}): string => {
  const { result, fitted } = curve;
  const units: Record<Quantity, string> = text.quantityUnits;
  const rows = mode.quantities.flatMap((quantity) => {
    const measured = session.data[quantity]?.measurement;
    const curve = result?.curves[quantityCurve(quantity)];

    return [
      ...(measured === undefined
        ? []
        : measured.temperature_k.map((temperature, at) =>
            [
              quantity,
              "experimental",
              numberText(temperature),
              numberText(measured.values[at] ?? null),
              units[quantity],
            ].join(","),
          )),
      ...(result === null || curve === undefined
        ? []
        : result.temperature_k.map((temperature, at) =>
            [
              quantity,
              fitted ? "fit" : "model",
              numberText(temperature),
              numberText(curve[at] ?? null),
              units[quantity],
            ].join(","),
          )),
    ];
  });

  return (
    headerWithParameters(header, mode, parameters) +
    [text.csvColumns, ...rows].join("\n") +
    "\n"
  );
};

const namedColumn = (
  name: string,
  values: readonly (number | null)[],
  energy: EnergyDisplay,
): ExportColumn => {
  const labels: Record<string, string | undefined> = text.curves;
  const energyLabels: Record<string, ((unit: string) => string) | undefined> =
    text.energyCurves;
  const energyLabel = energyLabels[name];

  return energyLabel === undefined
    ? { legend: labels[name] ?? name, values }
    : {
        legend: energyLabel(energy.unit),
        values: values.map((value) =>
          value === null ? null : value * energy.per_kelvin,
        ),
      };
};

export const derivedColumns = (
  graphs: readonly { kind: string; result: Schema<"CalcResponse"> }[],
  measuredPoints: Schema<"CalcResponse">["measured_points"],
  energy: EnergyDisplay,
  interpolated = false,
): ExportColumn[] => [
  ...graphs.flatMap(({ result }) => [
    { legend: text.columns.temperature, values: result.temperature_k },
    ...Object.entries(result.curves).map(([name, values]) =>
      namedColumn(name, values, energy),
    ),
  ]),
  ...Object.entries(measuredPoints ?? {}).flatMap(([name, points]) =>
    pair(
      text.columns.fromMeasurements(
        namedColumn(name, [], energy).legend,
        interpolated,
      ),
      points.temperature_k,
      points.values,
    ),
  ),
];

const NAME_UNITS: readonly (readonly [string, string])[] = [
  ["_w_ohm_per_k2", "W*Ohm/K^2"],
  ["_w_per_m_k2", "W/(m*K^2)"],
  ["_w_per_m_k", "W/(m*K)"],
  ["_cm2_per_v_s", "cm^2/(V*s)"],
  ["_v_per_k", "V/K"],
  ["_s_per_m", "S/m"],
  ["_per_cm3", "1/cm^3"],
  ["_ohm_m", "Ohm*m"],
  ["_m3_per_c", "m^3/C"],
  ["_k", "K"],
];

const unitOfName = (name: string): string =>
  NAME_UNITS.find(([suffix]) => name.endsWith(suffix))?.[1] ?? "";

export const derivedRows = (
  graphs: readonly { kind: string; result: Schema<"CalcResponse"> }[],
  measuredPoints: Schema<"CalcResponse">["measured_points"],
  fitted: boolean,
): string[] => {
  const rows = (
    name: string,
    curve: string,
    temperatureK: readonly number[],
    values: readonly (number | null)[],
  ) =>
    temperatureK.map((temperature, at) =>
      [
        name,
        curve,
        numberText(temperature),
        numberText(values[at] ?? null),
        unitOfName(name),
      ].join(","),
    );

  return [
    ...graphs.flatMap(({ result }) =>
      Object.entries(result.curves).flatMap(([name, values]) =>
        rows(name, fitted ? "fit" : "model", result.temperature_k, values),
      ),
    ),
    ...Object.entries(measuredPoints ?? {}).flatMap(([name, points]) =>
      rows(name, "experimental", points.temperature_k, points.values),
    ),
  ];
};

interface ParameterRecord {
  name: string;
  symbol: string;
  meaning: string;
  unit: string;
  /** As the screen shows it, in the unit of its control. */
  value: number;
  status: string;
}

type ModeParameter = Schema<"FitModeResponse">["parameters"][number];

// With no fit, a value the mode fits is the user's, so a file read alone does not mislead.
const parameterStatus = (
  parameter: ModeParameter,
  fit: FitState,
  effectiveHeld: readonly string[],
): string => {
  if (parameter.role === "fixed") {
    return text.status.fixed;
  }

  if (effectiveHeld.includes(parameter.name)) {
    return text.status.held;
  }
  const found = foundStatus(fit, parameter.name);

  if (found.kind === "free") {
    return found.afterFailure ? text.status.freeAfterFailure : text.status.free;
  }

  return found.status === "fixed" || found.status === "held"
    ? text.status[found.status]
    : text.status.found[found.status];
};

const parameterRecords = (
  mode: Schema<"FitModeResponse">,
  { selection, saved, fit, held }: ParametersOfFile,
): ParameterRecord[] => {
  const { scattering } = selection;
  const values = parameterValues(mode, saved, { ...selection, scattering });
  const effectiveHeld =
    fit.status === "done"
      ? (fit.result.held ?? held)
      : heldForFit(
          { ...selection, model: selection.model ?? null, fitMode: mode.id },
          held,
        );
  const units: Record<string, string | undefined> = text.units;

  return visibleParameters(mode, scattering).map((parameter) => {
    const value = values[parameter.name] ?? parameter.core_range.default;

    return {
      name: parameter.name,
      symbol: parameterSymbol(parameter.name),
      meaning: parameter.meaning,
      unit: units[parameter.display_unit] ?? parameter.display_unit,
      value: coreToDisplay(parameter, value),
      status: parameterStatus(parameter, fit, effectiveHeld),
    };
  });
};

/** μ at 0 K of a fit filled by μ at 300 K, as Results shows it. */
const levelRecord = (
  mode: Schema<"FitModeResponse">,
  fit: FitState,
): ParameterRecord[] => {
  const level = fit.status === "done" ? fit.result.derived_mu_0_k : null;
  const parameter = mode.parameters.find(({ name }) => name === "mu_300_k");

  if (level == null || parameter === undefined) {
    return [];
  }
  const units: Record<string, string | undefined> = text.units;

  return [
    {
      name: "derived_mu_0_k",
      symbol: fitText.levelSymbol,
      meaning: fitText.levelMeaning,
      unit: units[parameter.display_unit] ?? parameter.display_unit,
      value: coreToDisplay(parameter, level),
      status: text.status.derived,
    },
  ];
};

type DegeneracySelection = Pick<
  Selection,
  "scattering" | "band1Degeneracy" | "band2Degeneracy"
> &
  Partial<
    Pick<
      Selection,
      | "model"
      | "parameterization"
      | "bandConfiguration"
      | "netElectronDensityPerM3"
      | "bandOffsetSlopeEvPerK"
      | "carrierType"
      | "fitAbsoluteMass"
    >
  >;

const slopeRows = (selection: DegeneracySelection): string[][] => {
  const slope = offsetSlope({ model: null, ...selection });

  return slope === 0
    ? []
    : [
        [
          "band_offset_slope_ev_per_k",
          FIT_MODEL_STRINGS.explicitDpb.slopeSymbol,
          FIT_MODEL_STRINGS.explicitDpb.slopeMeaning,
          FIT_MODEL_STRINGS.explicitDpb.slopeUnitPlain,
          numberText(slope),
          text.status.fixed,
        ],
      ];
};

const explicitIdentityRows = (selection: DegeneracySelection): string[][] => {
  if (selection.model !== "dpb" || selection.parameterization === undefined) {
    return [];
  }

  return [
    [
      "parameterization",
      "parameterization",
      FIT_MODEL_STRINGS.explicitDpb.representationLabel,
      "",
      selection.parameterization,
      text.status.fixed,
    ],
    [
      "band_configuration",
      "band_configuration",
      FIT_MODEL_STRINGS.explicitDpb.configuration,
      "",
      selection.bandConfiguration ?? "vb_cb",
      text.status.fixed,
    ],
    ...(fillsByLevel(selection.parameterization)
      ? selection.carrierType === undefined
        ? []
        : [
            [
              "carrier_type",
              "carrier_type",
              FIT_MODEL_STRINGS.explicitDpb.carrierType,
              "",
              selection.carrierType,
              text.status.fixed,
            ],
          ]
      : selection.netElectronDensityPerM3 === undefined
        ? []
        : [
            [
              "net_electron_density_per_m3",
              FIT_MODEL_STRINGS.explicitDpb.densitySymbol,
              FIT_MODEL_STRINGS.explicitDpb.densityMeaning,
              FIT_MODEL_STRINGS.explicitDpb.densityUnit,
              numberText(selection.netElectronDensityPerM3),
              text.status.fixed,
            ],
          ]),
    ...slopeRows(selection),
  ];
};

const hasDegeneracy = (mode: Schema<"FitModeResponse">): boolean =>
  mode.degeneracy !== null && mode.degeneracy !== undefined;

const parameterTable = (
  mode: Schema<"FitModeResponse">,
  parameters: ParametersOfFile,
): string[] => {
  const { selection } = parameters;
  const lines = [
    ...parameterRecords(mode, parameters),
    ...levelRecord(mode, parameters.fit),
  ].map(({ symbol, meaning, unit, value, status }) =>
    [text.parameter(symbol, meaning, unit), numberText(value), status].join(
      "\t",
    ),
  );
  const degeneracy = hasDegeneracy(mode)
    ? [
        [
          text.parameter("N1, N2", fitText.degeneracyMeaning, ""),
          `${numberText(selection.band1Degeneracy)}, ${numberText(selection.band2Degeneracy)}`,
          text.status.fixed,
        ].join("\t"),
      ]
    : [];

  return [
    text.parameterColumns,
    ...explicitIdentityRows(selection).map((row) =>
      [
        text.parameter(row[1] ?? "", row[2] ?? "", row[3] ?? ""),
        row[4],
        row[5],
      ].join("\t"),
    ),
    ...lines,
    ...degeneracy,
  ];
};

export const parametersFile = ({
  header,
  mode,
  selection,
  saved,
  fit,
  held = [],
}: {
  header: readonly string[];
  mode: Schema<"FitModeResponse">;
  selection: DegeneracySelection;
  saved: Readonly<Record<string, number>> | undefined;
  fit: FitState;
  held?: readonly string[] | undefined;
}): string =>
  commented([...header, ...uncertaintyNotes(fit)]) +
  parameterTable(mode, { selection, saved, fit, held }).join("\n") +
  "\n";

export interface ParametersOfFile {
  selection: DegeneracySelection;
  saved: Readonly<Record<string, number>> | undefined;
  fit: FitState;
  held: readonly string[];
}

const headerWithParameters = (
  header: readonly string[],
  mode: Schema<"FitModeResponse">,
  { selection, saved, fit, held }: ParametersOfFile,
): string =>
  commented([
    ...header,
    ...uncertaintyNotes(fit),
    "",
    ...parameterTable(mode, { selection, saved, fit, held }),
    "",
  ]);

const uncertaintyNotes = (fit: FitState): string[] =>
  hasFittedValues(fit) ? [text.uncertaintyNote] : [];

export const csvField = (value: string): string =>
  /[",\n\r]/.test(value) ? `"${value.replaceAll('"', '""')}"` : value;

export const parametersCsv = ({
  header,
  mode,
  selection,
  saved,
  fit,
  held = [],
}: {
  header: readonly string[];
  mode: Schema<"FitModeResponse">;
  selection: DegeneracySelection;
  saved: Readonly<Record<string, number>> | undefined;
  fit: FitState;
  held?: readonly string[] | undefined;
}): string => {
  const records = [
    ...parameterRecords(mode, { selection, saved, fit, held }),
    ...levelRecord(mode, fit),
    ...(hasDegeneracy(mode)
      ? [
          {
            name: "band_1_degeneracy",
            symbol: "N1",
            meaning: fitText.degeneracyMeaning,
            unit: "",
            value: selection.band1Degeneracy,
            status: text.status.fixed,
          },
          {
            name: "band_2_degeneracy",
            symbol: "N2",
            meaning: fitText.degeneracyMeaning,
            unit: "",
            value: selection.band2Degeneracy,
            status: text.status.fixed,
          },
        ]
      : []),
  ];
  const rows = records.map((record) =>
    [
      record.name,
      record.symbol,
      record.meaning,
      record.unit,
      numberText(record.value),
      record.status,
    ]
      .map(csvField)
      .join(","),
  );

  return (
    commented([...header, ...uncertaintyNotes(fit)]) +
    [
      text.parameterCsvColumns,
      ...explicitIdentityRows(selection).map((row) =>
        row.map(csvField).join(","),
      ),
      ...rows,
    ].join("\n") +
    "\n"
  );
};

export const graphFile = (
  header: readonly string[],
  temperatureK: readonly number[],
  curves: readonly { name: string; values: readonly (number | null)[] }[],
  energy: EnergyDisplay,
): string =>
  commented(header) +
  table([
    { legend: text.columns.temperature, values: temperatureK },
    ...curves.map(({ name, values }) => namedColumn(name, values, energy)),
  ]);

type CurveKindOfFile = "experimental" | "interpolated" | "pre_fit" | "fit";

interface SeriesSource {
  temperature_k: readonly number[];
  values: readonly (number | null)[] | undefined;
}

const interpolatedOf = (
  interpolation: SessionState["interpolation"],
  quantity: Quantity,
): SeriesSource | undefined =>
  inUse(interpolation) ? interpolation.values[quantity] : undefined;

const curveOfResult = (
  result: Schema<"CalcResponse"> | null,
  column: string,
): SeriesSource | undefined =>
  result === null
    ? undefined
    : { temperature_k: result.temperature_k, values: result.curves[column] };

const seriesOf = (
  quantity: Quantity,
  curve: CurveKindOfFile,
  source: SeriesSource | undefined,
) =>
  source?.values === undefined
    ? []
    : [
        {
          quantity,
          curve,
          temperatureK: source.temperature_k,
          values: source.values,
        },
      ];

const series = (
  mode: Schema<"FitModeResponse">,
  session: Pick<SessionState, "data" | "interpolation">,
  preFit: Schema<"CalcResponse"> | null,
  fitted: Schema<"CalcResponse"> | null,
): {
  quantity: Quantity;
  curve: CurveKindOfFile;
  temperatureK: readonly number[];
  values: readonly (number | null)[];
}[] => {
  return mode.quantities.flatMap((quantity) => {
    const column = quantityCurve(quantity);
    const measured = session.data[quantity]?.measurement;
    const interpolated = interpolatedOf(session.interpolation, quantity);

    return [
      ...seriesOf(quantity, "experimental", measured),
      ...seriesOf(quantity, "interpolated", interpolated),
      ...seriesOf(quantity, "pre_fit", curveOfResult(preFit, column)),
      ...seriesOf(quantity, "fit", curveOfResult(fitted, column)),
    ];
  });
};

export const csvFile = ({
  header,
  mode,
  session,
  preFit,
  fitted,
  extra = [],
}: {
  header: readonly string[];
  mode: Schema<"FitModeResponse">;
  session: Pick<SessionState, "data" | "interpolation">;
  preFit: Schema<"CalcResponse"> | null;
  fitted: Schema<"CalcResponse"> | null;
  extra?: readonly string[] | undefined;
}): string => {
  const units: Record<Quantity, string> = text.quantityUnits;
  const rows = series(mode, session, preFit, fitted).flatMap(
    ({ quantity, curve, temperatureK, values }) =>
      temperatureK.map((temperature, at) =>
        [
          quantity,
          curve,
          numberText(temperature),
          numberText(values[at] ?? null),
          units[quantity],
        ].join(","),
      ),
  );

  return (
    commented(header) + [text.csvColumns, ...rows, ...extra].join("\n") + "\n"
  );
};

const readableTable = (
  temperatureK: readonly number[],
  columns: readonly {
    quantity: Quantity;
    values: readonly (number | null)[];
  }[],
): string =>
  table([
    { legend: text.readable.temperature, values: temperatureK },
    ...columns.map(({ quantity, values }) => ({
      legend: text.readable[quantity],
      values,
    })),
  ]);

const zipMetadata = (
  header: readonly string[],
  missing: readonly string[],
  absent: readonly { tab: string; failed: boolean }[],
): string =>
  [
    ...header,
    ...missing.map((kind) => text.zip.missing(text.zip.graph(kind))),
    ...absent.map(({ tab, failed }) =>
      failed
        ? text.zip.missing(text.zip.drawn(tab))
        : text.zip.notDrawn(text.zip.drawn(tab)),
    ),
  ]
    .map((line) => `${line}\n`)
    .join("");

export const zipEntries = ({
  header,
  mode,
  session,
  preFit,
  fitted,
  parameters,
  graphs,
  energy,
  missing = [],
  drawn = { files: {}, absent: [] },
}: {
  header: readonly string[];
  mode: Schema<"FitModeResponse">;
  session: Pick<SessionState, "data" | "interpolation">;
  preFit: Schema<"CalcResponse"> | null;
  fitted: Schema<"CalcResponse"> | null;
  parameters: string;
  graphs: readonly { kind: string; result: Schema<"CalcResponse"> }[];
  energy: EnergyDisplay;
  missing?: readonly string[] | undefined;
  drawn?:
    | {
        files: Readonly<Record<string, string>>;
        absent: readonly { tab: string; failed: boolean }[];
      }
    | undefined;
}): Record<string, string> => {
  const head = commented(header);
  const entries: Record<string, string> = {
    [text.zip.metadata]: zipMetadata(header, missing, drawn.absent),
    [text.zip.parameters]: parameters,
  };
  for (const { quantity, curve, temperatureK, values } of series(
    mode,
    session,
    null,
    null,
  )) {
    entries[text.zip.data(quantity, curve === "interpolated")] =
      head + readableTable(temperatureK, [{ quantity, values }]);
  }
  for (const [name, result] of [
    [text.zip.preFit, preFit],
    [text.zip.fit, fitted],
  ] as const) {
    if (result !== null) {
      entries[name] =
        head +
        readableTable(
          result.temperature_k,
          mode.quantities.flatMap((quantity) => {
            const values = result.curves[quantityCurve(quantity)];

            return values === undefined ? [] : [{ quantity, values }];
          }),
        );
    }
  }
  for (const { kind, result } of graphs) {
    entries[text.zip.graph(kind)] = graphFile(
      header,
      result.temperature_k,
      Object.entries(result.curves).map(([name, values]) => ({
        name,
        values,
      })),
      energy,
    );
  }
  for (const [tab, contents] of Object.entries(drawn.files)) {
    entries[text.zip.drawn(tab)] = contents;
  }

  return entries;
};

const legacyProvenance = (source: string): string => {
  try {
    const saved = JSON.parse(source) as {
      format?: string;
      version?: number;
      appVersion?: string;
      apiVersion?: string;
      migration?: unknown;
      content?: {
        selection?: unknown;
        parameters?: unknown;
        fit?: {
          request?: Record<string, unknown> | null;
          [key: string]: unknown;
        } | null;
        held?: unknown;
        customBounds?: unknown;
        fitStart?: unknown;
        units?: unknown;
      };
    };
    const fit = saved.content?.fit;
    const request = fit?.request;
    const compactFit =
      request == null
        ? fit
        : {
            ...fit,
            request: Object.fromEntries(
              Object.entries(request).filter(([key]) => key !== "measurements"),
            ),
          };

    return JSON.stringify({
      format: saved.format,
      version: saved.version,
      appVersion: saved.appVersion,
      apiVersion: saved.apiVersion,
      migration: saved.migration,
      ...(saved.content && {
        selection: saved.content.selection,
        parameters: saved.content.parameters,
        fit: compactFit,
        held: saved.content.held,
        customBounds: saved.content.customBounds,
        fitStart: saved.content.fitStart,
        units: saved.content.units,
      }),
    });
  } catch {
    return source;
  }
};
