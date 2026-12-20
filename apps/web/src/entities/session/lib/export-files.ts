import {
  coreToDisplay,
  FIT_MODEL_STRINGS,
  heldForFit,
  parameterSymbol,
  parameterValues,
  searchedBand,
  searchedBands,
  type Selection,
  visibleParameters,
} from "@entities/fit-model/@x/session";
import type { CalcResponse, FitModeDescription, Quantity } from "@shared/api";

import type { FitState, SessionState } from "../model/store";
import { type EnergyDisplay, quantityCurve } from "./chart-tabs";
import { fitAlgorithm } from "./fit-request";
import {
  foundStatus,
  hasFittedValues,
  type ResultIssue,
} from "./result-summary";

// The parameters a nested fit places on its grids (DPB, TPB, KPB).
const GRID_CHOSEN = new Set([
  "band_offset_k",
  "mass_ratio",
  "b2.edge_offset_k",
  "b2.mass_ratio",
  "b3.edge_offset_k",
  "b3.mass_ratio",
]);
import type { LimitedRange } from "@entities/measurement/@x/session";
import { SHARED_STRINGS } from "@shared/config";

import { SESSION_STRINGS } from "../config/strings";

const { export: text, fit: fitText } = SESSION_STRINGS;

export interface ExportColumn {
  legend: string;
  values: readonly (number | null)[];
}

/** A decimal point and full precision for programs; nothing for a non-finite value. */
export function numberText(value: number | null): string {
  return value === null || !Number.isFinite(value) ? "" : String(value);
}

/**
 * As the desktop's `save_data`: tab-separated, a heading line, empty fields past a short column.
 */
export function table(columns: readonly ExportColumn[]): string {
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
}

export function commented(lines: readonly string[]): string {
  return lines.map((line) => `# ${line}\n`).join("");
}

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

function fitLine(fit: FitState): string {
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
}

/** Source versions stay distinct: a newly deployed server does not relabel an old fit. */
export function coreVersionLines(
  serverVersion: string | null | undefined,
  fit: FitState,
  curveVersions: readonly (string | undefined)[] = [],
): string[] {
  return [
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
}

/** Every file keeps these, including that physical adequacy is not assessed. */
function fitQualifiers(context: ExportContext): string[] {
  return [
    ...(context.fit.status === "done" &&
    context.fit.result.diagnostics?.engine?.nested != null
      ? [
          (context.fit.result.diagnostics.engine.nested.bands ?? 2) === 3
            ? fitText.algorithm.bandsFromGrids(
                context.fit.result.diagnostics.engine.nested.points,
                searchedBands(context.fit.result.diagnostics.engine.nested),
                context.fit.result.diagnostics.engine.nested.bands_kept ?? [],
                context.fit.result.diagnostics.engine.nested.settled !== false,
                "hall" in context.fit.result.diagnostics.engine.errors
                  ? "S and R_H"
                  : "S",
              )
            : fitText.algorithm.bandsFromGrid(
                context.fit.result.diagnostics.engine.nested.points,
                context.fit.result.diagnostics.engine.nested.band_2_kept,
                "hall" in context.fit.result.diagnostics.engine.errors
                  ? "S and R_H"
                  : "S",
                searchedBand(context.fit.result.diagnostics.engine.nested),
              ),
        ]
      : []),
    ...(context.fit.status === "done" &&
    (context.fit.result.diagnostics?.engine?.band_parameters_from ===
      "seebeck" ||
      context.fit.result.diagnostics?.engine?.band_parameters_from === "nested")
      ? [
          fitText.algorithm.bandsFromSeebeck(
            // A nested fit chose the band offsets and mass ratios on its grids, not from S alone.
            (context.fit.result.diagnostics.engine.conditional_on ?? [])
              .filter(
                (name) =>
                  context.fit.status !== "done" ||
                  context.fit.result.diagnostics?.engine
                    ?.band_parameters_from !== "nested" ||
                  !GRID_CHOSEN.has(name),
              )
              .join(", "),
          ),
        ]
      : []),
    ...(context.fit.status === "done" && context.fit.result.diagnostics != null
      ? [
          fitText.diagnostics.termination(
            context.fit.result.diagnostics.termination,
          ),
          fitText.diagnostics.notAssessed,
        ]
      : []),
  ];
}

export function exportHeader(context: ExportContext): string[] {
  const { selection } = context;

  return [
    text.header.app(context.appVersion, context.apiVersion),
    ...coreVersionLines(
      context.serverCoreVersion,
      context.fit,
      context.curveCoreVersions,
    ),
    text.header.date(context.date),
    ...(selection.model === "dpb" &&
    selection.parameterization === "explicit_fermi_v1"
      ? [
          FIT_MODEL_STRINGS.explicitDpb.fermiIdentity(
            selection.bandConfiguration ?? "vb_cb",
            selection.carrierType,
          ),
        ]
      : []),
    ...(selection.model === "dpb" &&
    selection.parameterization === "explicit_density_v1" &&
    selection.netElectronDensityPerM3 !== undefined
      ? [
          FIT_MODEL_STRINGS.explicitDpb.identity(
            selection.bandConfiguration ?? "vb_cb",
            selection.netElectronDensityPerM3,
          ),
        ]
      : []),
    ...(selection.model === "dpb" && selection.legacySource
      ? [
          FIT_MODEL_STRINGS.explicitDpb.legacyResult,
          legacyProvenance(selection.legacySource),
        ]
      : []),
    ...(context.demo ? [text.header.demo] : []),
    text.header.model(context.modelId.toUpperCase(), context.modeLabel),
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
    ...(context.degeneracy
      ? [
          text.header.degeneracies(
            numberText(selection.band1Degeneracy),
            numberText(selection.band2Degeneracy),
          ),
        ]
      : []),
    fitLine(context.fit),
    ...(context.fit.status === "idle"
      ? []
      : [
          fitText.algorithm.provenance(
            context.fit.status === "done"
              ? (context.fit.result.algorithm ?? fitText.algorithm.unknown)
              : fitAlgorithm(selection),
          ),
        ]),
    ...fitQualifiers(context),
    ...(context.fit.status === "done" && context.fit.result.diagnostics != null
      ? [JSON.stringify(context.fit.result.diagnostics)]
      : []),
    ...(context.run ?? []),
    ...context.issues.map(({ id, severity, text: issue }) =>
      text.header.issue(fitText.issueSeverity[severity], issue, id),
    ),
  ];
}

export function exportShortHeader(context: ExportContext): string[] {
  const { selection } = context;

  return [
    text.header.app(context.appVersion, context.apiVersion),
    text.header.date(context.date),
    ...(selection.model === "dpb" && selection.legacySource
      ? [FIT_MODEL_STRINGS.explicitDpb.legacyResult]
      : []),
    ...(context.demo ? [text.header.demo] : []),
    text.header.model(context.modelId.toUpperCase(), context.modeLabel),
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
    ...(context.interpolation ?? []),
    fitLine(context.fit),
    ...fitQualifiers(context),
    ...(context.rmse ?? []),
    ...context.issues.map(({ id, severity, text: issue }) =>
      text.header.issue(fitText.issueSeverity[severity], issue, id),
    ),
  ];
}

export function modeLabel(mode: FitModeDescription): string {
  return mode.quantities
    .map(
      (quantity: Quantity) => SHARED_STRINGS.data.quantities[quantity].symbol,
    )
    .join(" + ");
}

function pair(
  legend: string,
  temperatureK: readonly number[],
  values: readonly (number | null)[] | undefined,
): ExportColumn[] {
  return values === undefined
    ? []
    : [
        { legend: text.columns.temperature, values: temperatureK },
        { legend, values },
      ];
}

/** Not while values for another range are on their way, as the session treats them then. */
function inUse(interpolation: SessionState["interpolation"]): boolean {
  return interpolation.enabled && !interpolation.loading;
}

export function dataFile(
  header: readonly string[],
  mode: FitModeDescription,
  session: Pick<SessionState, "data" | "interpolation">,
  preFit: CalcResponse | null,
  fitted: CalcResponse | null,
  extra: readonly ExportColumn[] = [],
): string {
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
}

export interface CurveInUse {
  result: CalcResponse | null;
  fitted: boolean;
}

export function shortDataFile(
  header: readonly string[],
  mode: FitModeDescription,
  session: Pick<SessionState, "data">,
  { result, fitted }: CurveInUse,
  parameters: ParametersOfFile,
): string {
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
}

export function shortCsvFile(
  header: readonly string[],
  mode: FitModeDescription,
  session: Pick<SessionState, "data">,
  { result, fitted }: CurveInUse,
  parameters: ParametersOfFile,
): string {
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
}

function namedColumn(
  name: string,
  values: readonly (number | null)[],
  energy: EnergyDisplay,
): ExportColumn {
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
}

export function derivedColumns(
  graphs: readonly { kind: string; result: CalcResponse }[],
  measuredPoints: CalcResponse["measured_points"],
  energy: EnergyDisplay,
  interpolated = false,
): ExportColumn[] {
  return [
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
}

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

function unitOfName(name: string): string {
  return NAME_UNITS.find(([suffix]) => name.endsWith(suffix))?.[1] ?? "";
}

export function derivedRows(
  graphs: readonly { kind: string; result: CalcResponse }[],
  measuredPoints: CalcResponse["measured_points"],
  fitted: boolean,
): string[] {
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
}

interface ParameterRecord {
  name: string;
  symbol: string;
  meaning: string;
  unit: string;
  /** As the screen shows it, in the unit of its control. */
  value: number;
  status: string;
}

function parameterRecords(
  mode: FitModeDescription,
  scattering: string | null,
  saved: Readonly<Record<string, number>> | undefined,
  fit: FitState,
  held: readonly string[],
  selection: DegeneracySelection,
): ParameterRecord[] {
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
    const found = foundStatus(fit, parameter.name);
    const value = values[parameter.name] ?? parameter.core_range.default;

    return {
      name: parameter.name,
      symbol: parameterSymbol(parameter.name),
      meaning: parameter.meaning,
      unit: units[parameter.display_unit] ?? parameter.display_unit,
      value: coreToDisplay(parameter, value),
      // With no fit, a value the mode fits is the user's, so a file read alone does not mislead.
      status:
        parameter.role === "fixed"
          ? text.status.fixed
          : effectiveHeld.includes(parameter.name)
            ? text.status.held
            : found.kind === "free"
              ? found.afterFailure
                ? text.status.freeAfterFailure
                : text.status.free
              : found.status === "fixed" || found.status === "held"
                ? text.status[found.status]
                : text.status.found[found.status],
    };
  });
}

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
      | "carrierType"
      | "fitAbsoluteMass"
    >
  >;

function explicitIdentityRows(selection: DegeneracySelection): string[][] {
  if (selection.model !== "dpb" || selection.parameterization === undefined)
    return [];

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
    ...(selection.parameterization === "explicit_fermi_v1"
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
  ];
}

function hasDegeneracy(mode: FitModeDescription): boolean {
  return mode.degeneracy !== null && mode.degeneracy !== undefined;
}

function parameterTable(
  mode: FitModeDescription,
  selection: DegeneracySelection,
  saved: Readonly<Record<string, number>> | undefined,
  fit: FitState,
  held: readonly string[],
): string[] {
  const lines = parameterRecords(
    mode,
    selection.scattering,
    saved,
    fit,
    held,
    selection,
  ).map(({ symbol, meaning, unit, value, status }) =>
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
}

export function parametersFile(
  header: readonly string[],
  mode: FitModeDescription,
  selection: DegeneracySelection,
  saved: Readonly<Record<string, number>> | undefined,
  fit: FitState,
  held: readonly string[] = [],
): string {
  return (
    commented([...header, ...uncertaintyNotes(fit)]) +
    parameterTable(mode, selection, saved, fit, held).join("\n") +
    "\n"
  );
}

export interface ParametersOfFile {
  selection: DegeneracySelection;
  saved: Readonly<Record<string, number>> | undefined;
  fit: FitState;
  held: readonly string[];
}

function headerWithParameters(
  header: readonly string[],
  mode: FitModeDescription,
  { selection, saved, fit, held }: ParametersOfFile,
): string {
  return commented([
    ...header,
    ...uncertaintyNotes(fit),
    "",
    ...parameterTable(mode, selection, saved, fit, held),
    "",
  ]);
}

function uncertaintyNotes(fit: FitState): string[] {
  return hasFittedValues(fit) ? [text.uncertaintyNote] : [];
}

export function csvField(value: string): string {
  return /[",\n\r]/.test(value) ? `"${value.replaceAll('"', '""')}"` : value;
}

export function parametersCsv(
  header: readonly string[],
  mode: FitModeDescription,
  selection: DegeneracySelection,
  saved: Readonly<Record<string, number>> | undefined,
  fit: FitState,
  held: readonly string[] = [],
): string {
  const records = [
    ...parameterRecords(
      mode,
      selection.scattering,
      saved,
      fit,
      held,
      selection,
    ),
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
}

export function graphFile(
  header: readonly string[],
  temperatureK: readonly number[],
  curves: readonly { name: string; values: readonly (number | null)[] }[],
  energy: EnergyDisplay,
): string {
  return (
    commented(header) +
    table([
      { legend: text.columns.temperature, values: temperatureK },
      ...curves.map(({ name, values }) => namedColumn(name, values, energy)),
    ])
  );
}

type CurveKindOfFile = "experimental" | "interpolated" | "pre_fit" | "fit";

function series(
  mode: FitModeDescription,
  session: Pick<SessionState, "data" | "interpolation">,
  preFit: CalcResponse | null,
  fitted: CalcResponse | null,
): {
  quantity: Quantity;
  curve: CurveKindOfFile;
  temperatureK: readonly number[];
  values: readonly (number | null)[];
}[] {
  return mode.quantities.flatMap((quantity) => {
    const column = quantityCurve(quantity);
    const measured = session.data[quantity]?.measurement;
    const interpolated = inUse(session.interpolation)
      ? session.interpolation.values[quantity]
      : undefined;
    const of = (
      curve: CurveKindOfFile,
      temperatureK: readonly number[] | undefined,
      values: readonly (number | null)[] | undefined,
    ) =>
      temperatureK === undefined || values === undefined
        ? []
        : [{ quantity, curve, temperatureK, values }];

    return [
      ...of("experimental", measured?.temperature_k, measured?.values),
      ...of("interpolated", interpolated?.temperature_k, interpolated?.values),
      ...of("pre_fit", preFit?.temperature_k, preFit?.curves[column]),
      ...of("fit", fitted?.temperature_k, fitted?.curves[column]),
    ];
  });
}

export function csvFile(
  header: readonly string[],
  mode: FitModeDescription,
  session: Pick<SessionState, "data" | "interpolation">,
  preFit: CalcResponse | null,
  fitted: CalcResponse | null,
  extra: readonly string[] = [],
): string {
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
}

function readableTable(
  temperatureK: readonly number[],
  columns: readonly {
    quantity: Quantity;
    values: readonly (number | null)[];
  }[],
): string {
  return table([
    { legend: text.readable.temperature, values: temperatureK },
    ...columns.map(({ quantity, values }) => ({
      legend: text.readable[quantity],
      values,
    })),
  ]);
}

export function zipEntries(
  header: readonly string[],
  mode: FitModeDescription,
  session: Pick<SessionState, "data" | "interpolation">,
  preFit: CalcResponse | null,
  fitted: CalcResponse | null,
  parameters: string,
  graphs: readonly { kind: string; result: CalcResponse }[],
  energy: EnergyDisplay,
  missing: readonly string[] = [],
  drawn: {
    files: Readonly<Record<string, string>>;
    absent: readonly { tab: string; failed: boolean }[];
  } = { files: {}, absent: [] },
): Record<string, string> {
  const head = commented(header);
  const entries: Record<string, string> = {
    [text.zip.metadata]: [
      ...header,
      ...missing.map((kind) => text.zip.missing(text.zip.graph(kind))),
      ...drawn.absent.map(({ tab, failed }) =>
        failed
          ? text.zip.missing(text.zip.drawn(tab))
          : text.zip.notDrawn(text.zip.drawn(tab)),
      ),
    ]
      .map((line) => `${line}\n`)
      .join(""),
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
}

function legacyProvenance(source: string): string {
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
}
