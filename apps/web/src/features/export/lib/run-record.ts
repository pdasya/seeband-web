import {
  coreToDisplay,
  defaultHeld,
  heldForFit,
  parameterSymbol,
  parameterValues,
  visibleParameters,
} from "@entities/fit-model";
import { type Role, unitDoubtMessage } from "@entities/measurement";
import { SESSION_STRINGS, type SessionState } from "@entities/session";
import type { Quantity, Schema } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";

import { numberText } from "./export-files";

const { export: exportText } = SESSION_STRINGS;
const { data: dataText } = SHARED_STRINGS;

export type RunState = Pick<
  SessionState,
  | "data"
  | "interpolation"
  | "fit"
  | "fitStartValues"
  | "fitStartNet"
  | "fitStartNumerical"
  | "selection"
  | "customBounds"
  | "held"
  | "parameters"
> &
  Partial<Pick<SessionState, "runs" | "restored">>;
const text = exportText.run;

/** A file with both ρ and σ columns gives ρ from one of them only. */
const rolesOf = (
  quantity: string,
  entry: SessionState["data"][keyof SessionState["data"]],
): readonly Role[] => {
  const loaded = entry?.measurement.loaded_as ?? quantity;

  return ["temperature", loaded as Role];
};

const roleLabel = (role: Role): string => {
  if (role === "temperature") {
    return text.temperature;
  }

  if (role === "conductivity") {
    return text.conductivity;
  }

  return dataText.quantities[role].symbol;
};

const valueText = (
  parameter: ReturnType<typeof visibleParameters>[number],
  core: number,
): string => {
  const units: Record<string, string | undefined> = exportText.units;
  const unit = units[parameter.display_unit] ?? parameter.display_unit;
  // Twelve figures: all a value holds, without the noise of converting units, as 0.04999999999997.
  const shown = numberText(
    Number(coreToDisplay(parameter, core).toPrecision(12)),
  );

  return unit === "" ? shown : `${shown} ${unit}`;
};

const inputLines = (
  state: RunState,
  mode: Schema<"FitModeResponse">,
): string[] =>
  mode.quantities.flatMap((quantity) => {
    const entry = state.data[quantity];

    if (entry === undefined) {
      return [];
    }
    const symbol = dataText.quantities[quantity].symbol;
    const source =
      entry.source.kind === "demo" ? text.demo : text.file(entry.source.name);
    const columns = (entry.readAs ?? [])
      .filter(({ role }) => rolesOf(quantity, entry).includes(role))
      .map(({ column, role, unit, unit_source: from }) =>
        text.column(
          roleLabel(role),
          column + 1,
          unit == null ? text.unitNotNamed : dataText.units[unit],
          from == null ? text.sourceUnknown : text.unitSource[from],
        ),
      );
    const doubts = (entry.unitDoubts ?? []).map((doubt) => {
      const item = (entry.readAs ?? []).find(
        ({ role }) =>
          role !== "temperature" && rolesOf(quantity, entry).includes(role),
      );
      const role: Role = item?.role ?? (quantity as Role);

      return text.doubt(
        symbol,
        unitDoubtMessage(doubt, role, item),
        entry.unitConfirmed === true,
      );
    });
    const { minTemperatureK: low, maxTemperatureK: high } = state.selection;
    const temperatures = entry.measurement.temperature_k;
    const inRange =
      low === null || high === null
        ? null
        : temperatures.filter((t) => t >= low && t <= high).length;

    return [
      text.input(symbol, source, columns.join("; ")),
      text.points(symbol, temperatures.length, inRange),
      ...doubts,
      ...(entry.signFlipped === true ? [text.signFlipped(symbol)] : []),
    ];
  });

export const interpolationLines = (
  state: RunState,
  mode: Schema<"FitModeResponse">,
): string[] => {
  const { interpolation } = state;
  const failed = interpolation.failed
    .filter((quantity) => mode.quantities.includes(quantity))
    .map((quantity) => dataText.quantities[quantity].symbol);

  return [
    interpolation.enabled ? text.interpolationOn : text.interpolationOff,
    ...(interpolation.enabled && failed.length > 0
      ? [text.interpolationFailed(failed.join(", "))]
      : []),
  ];
};

const valueLines = (
  state: RunState,
  mode: Schema<"FitModeResponse">,
): string[] => {
  const values = parameterValues(
    mode,
    state.parameters[mode.id],
    state.selection,
  );
  const listed = visibleParameters(mode, state.selection.scattering)
    .map((parameter) => {
      const value = values[parameter.name] ?? parameter.core_range.default;

      return `${parameterSymbol(parameter.name)} = ${valueText(parameter, value)}`;
    })
    .join(", ");

  return [text.values(listed)];
};

const startLines = (
  state: RunState,
  mode: Schema<"FitModeResponse">,
): string[] => {
  const start = state.fitStartValues;

  if (state.fit.status === "idle" || start === null) {
    return [];
  }
  const source =
    state.fitStartNet !== null
      ? text.fromNet(
          numberText(state.fitStartNet.min_temperature_k),
          numberText(state.fitStartNet.max_temperature_k),
        )
      : state.fitStartNumerical
        ? text.fromNumerical
        : text.fromScreen;
  const values = parameterValues(mode, start, state.selection);
  const listed = visibleParameters(mode, state.selection.scattering)
    .map((parameter) => {
      const value = values[parameter.name] ?? parameter.core_range.default;

      return `${parameterSymbol(parameter.name)} = ${valueText(parameter, value)}`;
    })
    .join(", ");

  return [text.start(source, listed)];
};

type DoneResult = Extract<RunState["fit"], { status: "done" }>["result"];

const resultHolds = (
  state: RunState,
  result: DoneResult,
): readonly string[] | undefined => {
  if (result.held !== undefined) {
    return result.held;
  }

  if (
    state.restored?.result === result &&
    state.restored.request?.held !== undefined
  ) {
    return state.restored.request.held;
  }
  const run = state.runs?.find((item) => item.result === result);

  return run ? heldForFit(run.selection, run.held) : undefined;
};

/** Older results can omit held; prefer the submitted request to later screen settings. */
export const recordedHolds = (
  state: RunState,
  modeId: string,
  defaults: readonly string[] = [],
): readonly string[] =>
  (state.fit.status === "done"
    ? resultHolds(state, state.fit.result)
    : undefined) ?? heldForFit(state.selection, state.held[modeId] ?? defaults);

type BoundsByName = Readonly<Record<string, Schema<"BoundsInput">>>;

const recordedBounds = (
  state: RunState,
  mode: Schema<"FitModeResponse">,
  result: DoneResult | null,
): { custom: BoundsByName; restored: boolean } => {
  const historical =
    result === null
      ? undefined
      : state.runs?.find((run) => run.result === result);
  const restored =
    result !== null && state.restored?.result === result
      ? state.restored.request
      : null;
  const custom =
    historical?.customBounds ??
    (restored === null ? state.customBounds[mode.id] : restored.bounds) ??
    {};

  return { custom, restored: restored !== null };
};

const boundText = (
  parameter: Schema<"FitModeResponse">["parameters"][number],
  chosen: Schema<"BoundsInput"> | undefined,
  restored: boolean,
  used: BoundsByName | undefined,
): string[] => {
  // As the answer says it ran; a fit converted from E_F may have had no bounds of μ.
  const range =
    used?.[parameter.name] ??
    (used !== undefined && parameter.name === "mu_300_k"
      ? undefined
      : (chosen ?? parameter.fit_bounds));

  if (range === undefined || range === null) {
    return [];
  }

  return [
    text.bound(
      parameterSymbol(parameter.name),
      valueText(parameter, range.lower),
      valueText(parameter, range.upper),
      chosen !== undefined &&
        (!restored ||
          chosen.lower !== parameter.fit_bounds?.lower ||
          chosen.upper !== parameter.fit_bounds?.upper),
    ),
  ];
};

const boundLines = (
  state: RunState,
  mode: Schema<"FitModeResponse">,
): string[] => {
  const result = state.fit.status === "done" ? state.fit.result : null;
  const { custom, restored } = recordedBounds(state, mode, result);
  const fitted = visibleParameters(mode, state.selection.scattering).filter(
    ({ role }) => role === "fitted",
  );
  const held = recordedHolds(state, mode.id, defaultHeld(mode)).filter((name) =>
    fitted.some((parameter) => parameter.name === name),
  );
  const bounds = fitted
    .filter(({ name }) => !held.includes(name))
    .flatMap((parameter) =>
      boundText(
        parameter,
        custom[parameter.name],
        restored,
        result?.accepted?.bounds,
      ),
    );
  // The API echoes what the request accepted; an older server's result has none.
  const accepted = result?.accepted;

  return [
    ...(bounds.length > 0 ? [text.bounds(bounds.join("; "))] : []),
    ...(accepted == null
      ? []
      : [text.accepted(accepted.band_1_degeneracy != null)]),
    ...(held.length > 0
      ? [text.held(held.map((name) => parameterSymbol(name)).join(", "))]
      : []),
  ];
};

export const rmseLines = (
  rmse: Schema<"CalcResponse">["rmse"] | "failed" | null,
  fitted: boolean,
): string[] => {
  if (rmse === null) {
    return [];
  }

  if (rmse === "failed") {
    return [text.rmseFailed];
  }
  const units: Record<string, string> = SESSION_STRINGS.fit.rmseUnits;

  return Object.entries(rmse).map(([quantity, { value, unit }]) =>
    text.rmse(
      dataText.quantities[quantity as keyof typeof dataText.quantities].symbol,
      value === null ? text.notFinite : numberText(value),
      units[unit] ?? unit,
      fitted,
    ),
  );
};

/** `rmse`: of the fitted curve if `fitted`, else of the values in use; "failed" or null if none. */
export const runLines = (
  state: RunState,
  mode: Schema<"FitModeResponse">,
  rmse: Schema<"CalcResponse">["rmse"] | "failed" | null,
  fitted: boolean,
): string[] => [
  ...inputLines(state, mode),
  ...interpolationLines(state, mode),
  ...valueLines(state, mode),
  ...startLines(state, mode),
  ...boundLines(state, mode),
  ...rmseLines(rmse, fitted),
];

const doubtOf = (
  entry: NonNullable<SessionState["data"][Quantity]>,
): "confirmed" | "open" | null => {
  if ((entry.unitDoubts ?? []).length === 0) {
    return null;
  }

  return entry.unitConfirmed === true ? "confirmed" : "open";
};

/** A fit from µV/K read as V/K must not look clean. */
export const unitSummary = (
  data: SessionState["data"],
  mode: Schema<"FitModeResponse">,
): string[] =>
  mode.quantities.flatMap((quantity) => {
    const entry = data[quantity];

    if (entry === undefined || entry.source.kind === "demo") {
      return [];
    }
    const read = entry.readAs ?? [];
    const own = read.find(
      ({ role }) =>
        role !== "temperature" && rolesOf(quantity, entry).includes(role),
    );
    const temperature = read.find(({ role }) => role === "temperature");

    if (own?.unit == null) {
      return [];
    }

    return [
      text.summary(
        roleLabel(own.role),
        dataText.units[own.unit],
        temperature?.unit === "C" ? dataText.units.C : null,
        doubtOf(entry),
      ),
    ];
  });
