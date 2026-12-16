import { PLAUSIBLE } from "@/data/firstRowCheck";
import { bandColor, bandOfCurve, FERMI_COLOR } from "@/model/bandColors";
import { issueReason, issueTemperatures } from "@/model/calcIssues";
import type {
  BandDiagramResponse,
  CalcResponse,
  ModelsResponse,
} from "@/api/client";
import type {
  ChartCurve,
  YLimit,
  ChartMeasurements,
  CurveColor,
  ReferenceLine,
} from "@/charts/figure";
import { coreToDisplay, parameterValues, shownValue } from "@/model/parameters";
import type { FitModeDescription } from "@/model/selection";
import type { CompositionBand } from "@/model/composition";
import type { ChartTab, Quantity, SessionState } from "@/session/store";
import { STRINGS } from "@/strings";

const { chart: text } = STRINGS;

/** Every choice of a chart, in the order of its select. */
export const CHART_TABS: readonly ChartTab[] = [
  "seebeck",
  "conductivity",
  "resistivity",
  "hall",
  "chemical_potential",
  "thermal_conductivity",
  "bipolar_thermal_conductivity",
  "lorenz_number",
  "bands",
  "carrier_concentration",
  "band_diagram",
];

/** What each tab with measurements draws, from the core's units to those of its axis. */
const QUANTITY_TABS: Record<
  Quantity,
  { curve: string; factor: number; axis: string }
> = {
  seebeck: { curve: "seebeck_v_per_k", factor: 1e6, axis: text.axes.seebeck },
  resistivity: {
    curve: "resistivity_ohm_m",
    factor: 1e6,
    axis: text.axes.resistivity,
  },
  hall: { curve: "hall_m3_per_c", factor: 1, axis: text.axes.hall },
};

/**
 * The y axis of S, ρ, R_H and σ spans at most what real samples give, in each chart's units, as the
 * first-row check takes them: |S| ≤ 3000 µV/K, ρ ≤ 10⁶ µΩ·m, |R_H| ≤ 10⁴ cm³/C (10⁻² m³/C) and
 * σ ≤ 10⁹ S/m. Within it the axis follows the curves; a model far off is cut at its edge.
 */
const Y_LIMITS: Record<Quantity | "conductivity", YLimit> = {
  seebeck: { min: -PLAUSIBLE.seebeck.max, max: PLAUSIBLE.seebeck.max },
  resistivity: { min: 0, max: PLAUSIBLE.resistivity.max },
  hall: { min: -PLAUSIBLE.hall.max * 1e-6, max: PLAUSIBLE.hall.max * 1e-6 },
  conductivity: { min: 0, max: PLAUSIBLE.conductivity.max },
};

/**
 * The widest spans of the charts the model alone draws, in their axes' units, past which a curve
 * is cut, as for the measured quantities. They are for drawing only: no value changes.
 * - κ_e and κ: 0–10⁴ W/(m·K), past LσT at the largest σ of the data check (10⁹ S/m, about 7300 at
 *   300 K).
 * - L: 0–5 × 10⁻⁸ W·Ω/K², past the nondegenerate limit for ionized impurities, 4(k_B/e)² ≈ 2.97.
 * - |n|: up to 10²⁷ cm⁻³, past a metal's 10²³ with the heaviest mass the bounds allow; no lower end,
 *   as a minority band can lie decades below 10⁸ (the log axis keeps 7 decades below its top).
 * - μ and E(k): ±15 eV, past the widest exploration bounds of E_F and the band offsets.
 * A curve wholly beyond its span says so on its chart.
 */
const DERIVED_LIMITS = {
  thermal: { min: 0, max: 1e4 },
  lorenz: { min: 0, max: 5 },
  carriers: { min: 0, max: 1e27 },
} as const satisfies Record<string, YLimit>;
const ENERGY_LIMIT_EV = 15;
// eV per kelvin, the Boltzmann constant, to put the energy limit in the chart's unit.
const BOLTZMANN_EV_PER_K = 8.617333262145179e-5;

function energyLimit(energy: EnergyDisplay): YLimit {
  const span = (ENERGY_LIMIT_EV / BOLTZMANN_EV_PER_K) * energy.per_kelvin;
  return { min: -span, max: span };
}

/** Whether a model curve lies wholly beyond its chart's span, so that the chart cannot show it. */
function beyondSpan(view: ChartTabView): boolean {
  const limit = view.yLimit;
  if (limit == null) return false;
  return view.curves.some((curve) => {
    const values = curve.values.filter(
      (value): value is number => value !== null && Number.isFinite(value),
    );
    return (
      values.length > 0 &&
      (values.every((value) => value > limit.max) ||
        values.every((value) => value < limit.min))
    );
  });
}

/** How a chart draws a quantity: its column in a measured result, its factor and its axis. */
export function quantityChart(quantity: Quantity): {
  curve: string;
  factor: number;
  axis: string;
} {
  return QUANTITY_TABS[quantity];
}

/** The column of a quantity in a measured result. */
export function quantityCurve(quantity: Quantity): string {
  return QUANTITY_TABS[quantity].curve;
}

const SEEBECK_TOTAL = QUANTITY_TABS.seebeck.curve;
const SEEBECK_BAND_1 = "seebeck_band_1_v_per_k";
const SEEBECK_BAND_2 = "seebeck_band_2_v_per_k";
const SEEBECK_BAND_3 = "seebeck_band_3_v_per_k";
const CHEMICAL_POTENTIAL = "chemical_potential_k";
const CONDUCTIVITY = "electrical_conductivity_s_per_m";
const THERMAL_CONDUCTIVITY = "thermal_conductivity_w_per_m_k";
const LORENZ = "lorenz_number_w_ohm_per_k2";
const LORENZ_BAND_1 = "lorenz_number_band_1_w_ohm_per_k2";
const LORENZ_BAND_2 = "lorenz_number_band_2_w_ohm_per_k2";
const LORENZ_BAND_3 = "lorenz_number_band_3_w_ohm_per_k2";
const LORENZ_DEGENERATE = "lorenz_number_degenerate_limit_w_ohm_per_k2";
const LORENZ_NONDEGENERATE = "lorenz_number_nondegenerate_limit_w_ohm_per_k2";
const THERMAL_SOMMERFELD = "thermal_conductivity_sommerfeld_w_per_m_k";
const THERMAL_BIPOLAR = "thermal_conductivity_bipolar_w_per_m_k";
const CARRIERS_BAND_1 = "carrier_concentration_band_1_per_cm3";
const CARRIERS_BAND_2 = "carrier_concentration_band_2_per_cm3";
const CARRIERS_BAND_3 = "carrier_concentration_band_3_per_cm3";

type CurveKind = FitModeDescription["curves"][number]["kind"];

/** The kinds of curve that charts ask for on top of the measured ones. */
export const DERIVED_KINDS_ASKED = [
  "chemical_potential",
  "seebeck_by_band",
  "electrical_conductivity",
  "thermal_conductivity",
  "carrier_concentration_by_band",
  "lorenz_number",
] as const;
export type DerivedKind = (typeof DERIVED_KINDS_ASKED)[number];

/** The kind of curve a tab asks for on top of the measured ones, as measurements need those. */
const DERIVED_KINDS: Partial<Record<ChartTab, DerivedKind>> = {
  chemical_potential: "chemical_potential",
  bands: "seebeck_by_band",
  conductivity: "electrical_conductivity",
  thermal_conductivity: "thermal_conductivity",
  // κ_bip comes with κ_e in the same answer.
  bipolar_thermal_conductivity: "thermal_conductivity",
  carrier_concentration: "carrier_concentration_by_band",
  lorenz_number: "lorenz_number",
};

function availabilityOf(mode: FitModeDescription, kind: CurveKind) {
  return mode.curves.find((curve) => curve.kind === kind);
}

/** What to ask for this tab, or null if it needs no other curves or its mode has none. */
export function derivedKind(
  tab: ChartTab,
  mode: FitModeDescription | undefined,
): DerivedKind | null {
  const kind = DERIVED_KINDS[tab];
  return kind !== undefined &&
    mode !== undefined &&
    availabilityOf(mode, kind)?.available === true
    ? kind
    : null;
}

/** Whether what the open tab draws comes from the measured request. */
export function drawsMeasuredCurves(
  tab: ChartTab,
  mode: FitModeDescription | undefined,
  data: SessionState["data"],
): boolean {
  // The total of S goes with the contributions, even with no data.
  if (tab === "bands") {
    return derivedKind(tab, mode) !== null;
  }
  // Its points come with the measured curves, from the ρ data.
  if (tab === "conductivity") {
    return (
      derivedKind(tab, mode) !== null &&
      data.resistivity !== undefined &&
      mode?.quantities.includes("resistivity") === true
    );
  }
  return isQuantityTab(tab) && mode?.quantities.includes(tab) === true;
}

/** Whether a tab shows a measured quantity, with its points. */
export function isQuantityTab(tab: ChartTab): tab is Quantity {
  return tab in QUANTITY_TABS;
}

/**
 * The parameter a mode names as the edge of band 2, by `band_2_edge` in its description, so that
 * no model's parameter name is written here. None for a mode with one band.
 */
export function band2EdgeParameter(mode: FitModeDescription | undefined) {
  const name = mode?.band_2_edge;
  return name == null
    ? undefined
    : mode?.parameters.find((parameter) => parameter.name === name);
}

/** The edge of band 2 above band 1, in K, from the current value or its default. */
export function band2EdgeK(
  mode: FitModeDescription | undefined,
  parameters: SessionState["parameters"],
): number | undefined {
  const edge = band2EdgeParameter(mode);
  return mode === undefined || edge === undefined
    ? undefined
    : parameterValues(mode, parameters[mode.id])[edge.name];
}

/**
 * The edge of band 2 as its field shows it, in the unit a user sees and to the same step, for the
 * band diagram's E_g. None for a mode with one band.
 */
export function band2EdgeShown(
  mode: FitModeDescription | undefined,
  parameters: SessionState["parameters"],
): number | undefined {
  const edge = band2EdgeParameter(mode);
  const value = band2EdgeK(mode, parameters);
  return edge === undefined || value === undefined
    ? undefined
    : shownValue(edge, coreToDisplay(edge, value));
}

/**
 * The edges of three bands relative to band 1, in K, for the lines on μ and for that tab only:
 * band 1 at 0, bands 2 and 3 at their offsets, from the current values or their defaults.
 */
export function compositionEdgesForTab(
  tab: ChartTab,
  mode: FitModeDescription | undefined,
  parameters: SessionState["parameters"],
): number[] | undefined {
  if (tab !== "chemical_potential" || mode === undefined) return undefined;
  const values = parameterValues(mode, parameters[mode.id]);
  const second = values["b2.edge_offset_k"];
  const third = values["b3.edge_offset_k"];
  if (second === undefined) return undefined;
  // Kane + parabolic has two bands, so no band 3.
  return third === undefined ? [0, second] : [0, second, third];
}

/** E_g for the line on μ, and for that tab only, so that other tabs do not follow its value. */
export function bandGapForTab(
  tab: ChartTab,
  mode: FitModeDescription | undefined,
  parameters: SessionState["parameters"],
): number | undefined {
  return tab === "chemical_potential"
    ? band2EdgeK(mode, parameters)
    : undefined;
}

function scaled(
  values: readonly (number | null)[],
  factor: number,
): (number | null)[] {
  return factor === 1
    ? [...values]
    : values.map((value) => (value === null ? null : value * factor));
}

interface EmptyState {
  title: string;
  text: string;
}

export interface ChartTabView {
  empty: EmptyState | null;
  /** The quantity's plausible span on the y axis, for S, ρ, R_H and σ. */
  yLimit?: YLimit | null;
  curves: ChartCurve[];
  measurements: ChartMeasurements | null;
  interpolated: ChartMeasurements | null;
  referenceLines: ReferenceLine[];
  yAxisTitle: string;
  description: string;
  /** Says what a chart with points only leaves out, or what is known to be wrong with it. */
  note: string | null;
  /** A logarithmic y axis, for values that span decades; they are all positive. */
  yAxisLog?: boolean;
  /** For a chart that is not against temperature. `scale: false` leaves out its values. */
  xAxis?: {
    title: string;
    scale: boolean;
    span: readonly [number, number] | null;
  };
}

const NO_CHART = {
  curves: [],
  measurements: null,
  interpolated: null,
  referenceLines: [],
  note: null,
};

/** How energies that come in K are shown, from the model descriptions, such as in eV. */
export type EnergyDisplay = ModelsResponse["energy_display"];

/** Until the descriptions come, in K as the core has them. No chart has a mode before then. */
export const ENERGY_IN_K: EnergyDisplay = { unit: "K", per_kelvin: 1 };

type ViewState = Pick<SessionState, "data" | "interpolation"> & {
  /** False when no temperature range is set, so that no curve is requested. */
  temperatureRangeSet?: boolean;
  /** R_H of the current values is asked for, in a mode that does not fit R_H. */
  hallFromValues?: boolean;
  /** The fit range, so that a note on a gap beyond it can say the fit does not use it. */
  fitRange?: { minK: number; maxK: number } | null;
  bandGapK?: number | undefined;
  bandConfiguration?: SessionState["selection"]["bandConfiguration"];
  parameterization?:
    SessionState["selection"]["parameterization"] | "band_composition_v1";
  /** The bands of a three-band selection, which name the bands of its diagram and curves. */
  bands?: readonly CompositionBand[];
  /** The edges of three bands relative to band 1, in K, for the lines on μ. */
  bandEdgesK?: readonly number[];
  energy: EnergyDisplay;
};

function energies(
  values: readonly (number | null)[],
  energy: EnergyDisplay,
): (number | null)[] {
  return scaled(values, energy.per_kelvin);
}

function curveOf(
  result: CalcResponse | null,
  name: string,
  factor: number,
  label: string,
  style: Pick<ChartCurve, "color" | "dashed" | "dotted"> = {},
): ChartCurve[] {
  const values = result?.curves[name];
  return result === null || values === undefined
    ? []
    : [
        {
          id: name,
          label,
          temperatureK: result.temperature_k,
          values: scaled(values, factor),
          ...style,
        },
      ];
}

function quantityView(
  quantity: Quantity,
  mode: FitModeDescription | undefined,
  state: ViewState,
  measured: CalcResponse | null,
): ChartTabView {
  const { curve, factor, axis } = QUANTITY_TABS[quantity];
  const words = text.quantityTabs[quantity];
  const base = {
    yAxisTitle: axis,
    description: words.description,
    yLimit: Y_LIMITS[quantity],
  };
  const data = state.data[quantity];
  const entry = data?.measurement;
  const inMode = mode?.quantities.includes(quantity) === true;
  // R_H of the current values, which a mode that does not fit R_H still draws: the caller passes
  // the answer of `hallFromParametersRequest` for it.
  const fromValues =
    !inMode &&
    quantity === "hall" &&
    (state.hallFromValues === true || measured?.curves[curve] !== undefined);
  if (entry === undefined && mode === undefined) {
    // The descriptions are still loading, or failed: no reason to say the mode lacks it.
    return { ...NO_CHART, ...base, empty: text.modelLoading };
  }
  if (
    entry === undefined &&
    inMode &&
    (mode?.disabled === true || state.temperatureRangeSet === false)
  ) {
    // No request goes out, so nothing else would explain the empty chart.
    return { ...NO_CHART, ...base, empty: text.noModelCurve };
  }
  if (entry === undefined && !inMode && !fromValues) {
    return {
      ...NO_CHART,
      ...base,
      empty: { title: text.notInThisMode.title, text: words.notInMode },
    };
  }
  const interpolated = state.interpolation.values[quantity];
  // ρ from a σ file is 1/σ, which the chart names, as its points are not what was loaded.
  const fromSigma = entry?.loaded_as === "conductivity";
  return {
    ...NO_CHART,
    ...base,
    empty: null,
    curves:
      inMode || fromValues ? curveOf(measured, curve, factor, text.model) : [],
    measurements:
      entry === undefined
        ? null
        : {
            // Demo data say what they are wherever they appear.
            label:
              data?.source.kind === "demo"
                ? text.measurementsDemo
                : fromSigma
                  ? text.measurementsFromSigma
                  : text.measurements,
            temperatureK: entry.temperature_k,
            values: scaled(entry.values, factor),
          },
    interpolated:
      interpolated === undefined
        ? null
        : {
            label: text.interpolated,
            temperatureK: interpolated.temperature_k,
            values: scaled(interpolated.values, factor),
          },
    note: fromValues
      ? text.hallFromValuesNote
      : !inMode
        ? words.notInMode
        : fromSigma
          ? text.resistivityFromSigmaNote
          : null,
  };
}

function unavailable(
  mode: FitModeDescription | undefined,
  kind: CurveKind,
): EmptyState {
  const reason = mode === undefined ? null : availabilityOf(mode, kind)?.reason;
  const known: Record<string, EmptyState | undefined> = text.unavailable;
  return (reason != null ? known[reason] : undefined) ?? text.notInThisMode;
}

function chemicalPotentialView(
  mode: FitModeDescription | undefined,
  state: ViewState,
  derived: CalcResponse | null,
): ChartTabView {
  const base = {
    yAxisTitle: text.axes.chemicalPotential(state.energy.unit),
    description: text.chemicalPotentialDescription,
    yLimit: energyLimit(state.energy),
  };
  if (derivedKind("chemical_potential", mode) === null) {
    return {
      ...NO_CHART,
      ...base,
      empty: unavailable(mode, "chemical_potential"),
    };
  }
  // Band 2 lies at E_g in a mode with one, and an edge of a band lies at 0.
  const { bandGapK } = state;
  return {
    ...NO_CHART,
    ...base,
    empty: null,
    curves: curveOf(
      derived,
      CHEMICAL_POTENTIAL,
      state.energy.per_kelvin,
      text.chemicalPotential,
    ),
    referenceLines:
      state.bands !== undefined && state.bandEdgesK !== undefined
        ? state.bands.map((band, index) => ({
            value: (state.bandEdgesK?.[index] ?? 0) * state.energy.per_kelvin,
            label: text.compositionEdge(
              index + 1,
              STRINGS.composition.types[band.type],
              band.type === "vb",
            ),
          }))
        : bandGapK === undefined
          ? [{ value: 0, label: text.bandEdge }]
          : [
              { value: 0, label: text.band1Top },
              {
                value: bandGapK * state.energy.per_kelvin,
                label: state.bandConfiguration
                  ? text.band2Edge
                  : text.band2Bottom,
              },
            ],
  };
}

// σ's points are 1/ρ of the ρ data, which the server calculates with the measured curves.
function conductivityView(
  mode: FitModeDescription | undefined,
  state: ViewState,
  measured: CalcResponse | null,
  derived: CalcResponse | null,
): ChartTabView {
  const base = {
    yAxisTitle: text.axes.conductivity,
    description: text.conductivityDescription,
    yLimit: Y_LIMITS.conductivity,
  };
  if (derivedKind("conductivity", mode) === null) {
    return {
      ...NO_CHART,
      ...base,
      empty: unavailable(mode, "electrical_conductivity"),
    };
  }
  // The server's 1/ρ of the ρ data the measured request sent. An answer stays while the next is on
  // its way, so its points are named by the data they are at, and left out if they fit neither.
  const answer = measured?.measured_points?.[CONDUCTIVITY];
  const from =
    answer === undefined ? null : pointsSource(answer.temperature_k, state);
  const points = from === null ? undefined : answer;
  // From σ data, the points are 1/ρ of ρ = 1/σ: σ as loaded, to the last digit or so.
  const fromSigma =
    state.data.resistivity?.measurement.loaded_as === "conductivity";
  return {
    ...NO_CHART,
    ...base,
    empty: null,
    curves: curveOf(derived, CONDUCTIVITY, 1, text.model),
    measurements:
      points === undefined
        ? null
        : {
            label:
              from === "interpolated"
                ? text.conductivityPointsInterpolated
                : fromSigma
                  ? text.conductivityPointsFromSigma
                  : text.conductivityPoints,
            temperatureK: points.temperature_k,
            values: points.values,
          },
    note:
      points === undefined
        ? text.conductivityNote
        : fromSigma && from === "measured"
          ? text.conductivityPointsFromSigmaNote
          : text.conductivityPointsNote,
  };
}

/** Which ρ the points of σ are at: those in use now, measured or interpolated, or neither. */
function pointsSource(
  temperatureK: readonly number[],
  state: ViewState,
): "measured" | "interpolated" | null {
  const within = (grid: readonly number[] | undefined) =>
    grid !== undefined &&
    temperatureK.length > 0 &&
    temperatureK.every((temperature) => grid.includes(temperature));
  if (state.interpolation.enabled) {
    return within(state.interpolation.values.resistivity?.temperature_k)
      ? "interpolated"
      : null;
  }
  return within(state.data.resistivity?.measurement.temperature_k)
    ? "measured"
    : null;
}

/** A curve the derived request gives alone, with what is said about it. */
function derivedView(
  tab: ChartTab,
  mode: FitModeDescription | undefined,
  derived: CalcResponse | null,
  shown: {
    curves: (result: CalcResponse | null) => ChartCurve[];
    yAxisTitle: string;
    description: string;
    note: string | null;
    referenceLines?: (result: CalcResponse | null) => ReferenceLine[];
    yAxisLog?: boolean;
    yLimit?: YLimit;
  },
): ChartTabView {
  const base = {
    yAxisTitle: shown.yAxisTitle,
    description: shown.description,
    ...(shown.yAxisLog === true ? { yAxisLog: true } : {}),
    ...(shown.yLimit === undefined ? {} : { yLimit: shown.yLimit }),
  };
  const kind = DERIVED_KINDS[tab];
  if (kind === undefined || derivedKind(tab, mode) === null) {
    return {
      ...NO_CHART,
      ...base,
      empty: unavailable(mode, kind ?? "measured"),
    };
  }
  return {
    ...NO_CHART,
    ...base,
    empty: null,
    curves: shown.curves(derived),
    referenceLines: shown.referenceLines?.(derived) ?? [],
    note: shown.note,
  };
}

/**
 * A limit from the server, such as one of L: a horizontal line when it is constant, else a curve
 * in the same style, such as a Kane band's nondegenerate L, which changes with T.
 */
function referenceOf(
  result: CalcResponse | null,
  name: string,
  factor: number,
  label: string,
  labelBelow = false,
): ReferenceLine[] {
  const values = result?.curves[name];
  const finite = (values ?? []).filter(
    (entry): entry is number => entry !== null && Number.isFinite(entry),
  );
  const first = finite[0];
  const last = finite.at(-1);
  if (
    result === null ||
    values === undefined ||
    first === undefined ||
    last === undefined
  ) {
    return [];
  }
  const below = labelBelow ? { labelBelow } : {};
  const constant = finite.every(
    (entry) => Math.abs(entry - first) <= 1e-12 * Math.abs(first),
  );
  return constant
    ? [{ value: first * factor, label, ...below }]
    : [
        {
          value: last * factor,
          label,
          ...below,
          curve: {
            temperatureK: result.temperature_k,
            values: scaled(values, factor),
          },
        },
      ];
}

function thermalConductivityView(
  mode: FitModeDescription | undefined,
  derived: CalcResponse | null,
): ChartTabView {
  return derivedView("thermal_conductivity", mode, derived, {
    curves: (result) => [
      ...curveOf(result, THERMAL_CONDUCTIVITY, 1, text.thermalConductivity, {
        color: "blue",
      }),
      ...curveOf(
        result,
        THERMAL_SOMMERFELD,
        1,
        text.thermalConductivitySommerfeld,
        { color: "orange", dashed: true },
      ),
    ],
    yAxisTitle: text.axes.thermalConductivity,
    yLimit: DERIVED_LIMITS.thermal,
    description: text.thermalConductivityDescription,
    note: text.thermalConductivityNote,
  });
}

/** κ_bip and κ_e + κ_bip, which the core gives for models with more than one band (#312). */
function bipolarThermalConductivityView(
  mode: FitModeDescription | undefined,
  derived: CalcResponse | null,
): ChartTabView {
  const view = derivedView("bipolar_thermal_conductivity", mode, derived, {
    curves: (result) => {
      const bipolar = result?.curves[THERMAL_BIPOLAR];
      const electronic = result?.curves[THERMAL_CONDUCTIVITY];
      if (result === null || bipolar === undefined) return [];
      const total =
        electronic === undefined
          ? []
          : [
              {
                id: "thermal_conductivity_with_bipolar_w_per_m_k",
                label: text.thermalConductivityWithBipolar,
                temperatureK: result.temperature_k,
                values: bipolar.map((value, point) => {
                  const other = electronic[point];
                  return value === null || other === null || other === undefined
                    ? null
                    : value + other;
                }),
                color: "orange" as const,
                dashed: true,
              },
            ];
      return [
        ...curveOf(
          result,
          THERMAL_BIPOLAR,
          1,
          text.thermalConductivityBipolar,
          {
            color: "blue",
          },
        ),
        ...total,
      ];
    },
    yAxisTitle: text.axes.thermalConductivityBipolar,
    yLimit: DERIVED_LIMITS.thermal,
    description: text.thermalConductivityBipolarDescription,
    note: text.thermalConductivityBipolarNote,
  });
  // One band has no bipolar part: its answer comes without the curve.
  return view.empty === null &&
    derived !== null &&
    derived.curves[THERMAL_BIPOLAR] === undefined
    ? { ...view, curves: [], note: null, empty: text.oneBandNoBipolar }
    : view;
}

/** The legend of band i: its type for three bands, else the given text. */
function bandName(
  bands: readonly CompositionBand[] | undefined,
  index: number,
  otherwise: string,
  name: (band: number, kind: string) => string = text.compositionBand,
): string {
  const band = bands?.[index - 1];
  return band === undefined
    ? otherwise
    : name(index, STRINGS.composition.types[band.type]);
}

function lorenzView(
  mode: FitModeDescription | undefined,
  derived: CalcResponse | null,
  bandsOf?: readonly CompositionBand[],
): ChartTabView {
  const bands = derived?.curves[LORENZ_BAND_1] !== undefined;
  // A Kane band's nondegenerate limit falls below the parabolic 2 (k_B/e)²: SKB draws its own,
  // and Kane + parabolic keeps the parabolic line, named so.
  const kane = mode?.id.startsWith("skb_") === true;
  const kaneParabolic = mode?.id.startsWith("kpb_") === true;
  return derivedView("lorenz_number", mode, derived, {
    curves: (result) => [
      ...curveOf(result, LORENZ, 1e8, text.lorenz, {
        color: "blue",
      }),
      ...curveOf(result, LORENZ_BAND_1, 1e8, bandName(bandsOf, 1, text.band1), {
        color: "orange",
        dashed: true,
      }),
      ...curveOf(result, LORENZ_BAND_2, 1e8, bandName(bandsOf, 2, text.band2), {
        color: "teal",
        dashed: true,
      }),
      ...curveOf(result, LORENZ_BAND_3, 1e8, bandName(bandsOf, 3, text.band3), {
        color: "purple",
        dashed: true,
      }),
    ],
    referenceLines: (result) => [
      ...referenceOf(result, LORENZ_DEGENERATE, 1e8, text.lorenzDegenerate),
      ...referenceOf(
        result,
        LORENZ_NONDEGENERATE,
        1e8,
        kaneParabolic
          ? text.lorenzNondegenerateParabolic
          : text.lorenzNondegenerate,
        // Nondegenerate bands lie on this line, so its label goes under it.
        true,
      ),
    ],
    yAxisTitle: text.axes.lorenz,
    yLimit: DERIVED_LIMITS.lorenz,
    description: text.lorenzDescription,
    // Why the total can lie above both bands, and what one band tends to.
    note:
      derived?.curves[LORENZ_BAND_3] !== undefined
        ? text.lorenzThreeBandsNote
        : kaneParabolic
          ? text.lorenzKaneParabolicNote
          : bands
            ? text.lorenzTwoBandsNote
            : kane
              ? text.lorenzKaneNote
              : text.lorenzNote,
  });
}

/**
 * One band's carrier density as its magnitude, for a log axis, named by its carriers: the core
 * gives electron densities as positive and hole densities as negative.
 */
function carrierMagnitude(
  result: CalcResponse | null,
  name: string,
  band: string,
  color: CurveColor,
): ChartCurve[] {
  const values = result?.curves[name];
  if (result === null || values === undefined) return [];
  const signed = values.find(
    (value): value is number =>
      value !== null && Number.isFinite(value) && value !== 0,
  );
  const carriers =
    signed === undefined
      ? band
      : text.carriersOfBand(band, signed < 0 ? "holes" : "electrons");
  return [
    {
      id: name,
      label: carriers,
      temperatureK: result.temperature_k,
      values: values.map((value) =>
        value === null || value === 0 ? null : Math.abs(value),
      ),
      color,
      dashed: true,
    },
  ];
}

// Without R_H data, the core sizes n with m₁ = 1, and the description marks the curve relative.
function carrierConcentrationView(
  mode: FitModeDescription | undefined,
  derived: CalcResponse | null,
  bandsOf?: readonly CompositionBand[],
): ChartTabView {
  const relative =
    mode !== undefined &&
    availabilityOf(mode, "carrier_concentration_by_band")?.relative === true;
  return derivedView("carrier_concentration", mode, derived, {
    curves: (result) =>
      (
        [
          [CARRIERS_BAND_1, bandName(bandsOf, 1, text.band1), "orange"],
          [CARRIERS_BAND_2, bandName(bandsOf, 2, text.band2), "teal"],
          [CARRIERS_BAND_3, bandName(bandsOf, 3, text.band3), "purple"],
        ] as const
      ).flatMap(([name, label, color]) =>
        carrierMagnitude(result, name, label, color),
      ),
    yAxisLog: true,
    yLimit: DERIVED_LIMITS.carriers,
    yAxisTitle: text.axes.carrierConcentration,
    description: text.carrierConcentrationDescription,
    note: relative
      ? derived?.curves[CARRIERS_BAND_3] !== undefined
        ? text.carrierConcentrationRelativeThreeBands
        : text.carrierConcentrationRelative
      : null,
  });
}

function bandsView(
  mode: FitModeDescription | undefined,
  measured: CalcResponse | null,
  derived: CalcResponse | null,
  bandsOf?: readonly CompositionBand[],
): ChartTabView {
  const base = {
    yAxisTitle: text.axes.seebeck,
    description: text.bandsDescription,
    yLimit: Y_LIMITS.seebeck,
  };
  if (derivedKind("bands", mode) === null) {
    return {
      ...NO_CHART,
      ...base,
      empty: unavailable(mode, "seebeck_by_band"),
    };
  }
  const { factor } = QUANTITY_TABS.seebeck;
  return {
    ...NO_CHART,
    ...base,
    empty: null,
    curves: [
      ...curveOf(measured, SEEBECK_TOTAL, factor, text.totalS, {
        color: "blue",
      }),
      ...curveOf(
        derived,
        SEEBECK_BAND_1,
        factor,
        bandName(
          bandsOf,
          1,
          text.band1Contribution,
          text.compositionContribution,
        ),
        {
          color: "orange",
          dashed: true,
        },
      ),
      ...curveOf(
        derived,
        SEEBECK_BAND_2,
        factor,
        bandName(
          bandsOf,
          2,
          text.band2Contribution,
          text.compositionContribution,
        ),
        {
          color: "teal",
          dashed: true,
        },
      ),
      ...curveOf(
        derived,
        SEEBECK_BAND_3,
        factor,
        bandName(
          bandsOf,
          3,
          text.band3Contribution,
          text.compositionContribution,
        ),
        {
          color: "purple",
          dashed: true,
        },
      ),
    ],
  };
}

/** Band i of a composition, by its type, as explicit DPB names its two. */
function compositionBandLabel(
  name: string,
  bands: readonly CompositionBand[],
  labels: Record<string, string>,
): string {
  const index = /^band_(\d+)_energy_k$/.exec(name)?.[1];
  const band = index === undefined ? undefined : bands[Number(index) - 1];
  return band === undefined || index === undefined
    ? (labels[name] ?? name)
    : STRINGS.explicitDpb.bandLabel(
        Number(index),
        STRINGS.composition.types[band.type],
      );
}

function curveColorOf(name: string): Pick<ChartCurve, "color"> {
  const band = bandOfCurve(name);
  if (band !== null) return { color: bandColor(band) };
  return name.startsWith("fermi_energy") ? { color: FERMI_COLOR } : {};
}

/** What a tab shows, from the answers and session. It calculates nothing but units. */
function bandDiagramView(
  mode: FitModeDescription | undefined,
  diagram: BandDiagramResponse | null,
  energy: EnergyDisplay,
  configuration?: SessionState["selection"]["bandConfiguration"],
  parameterization?: ViewState["parameterization"],
  bands?: readonly CompositionBand[],
): ChartTabView {
  const { fit } = STRINGS;
  const labels: Record<string, string> = text.diagramCurves;
  const issueTexts: Record<string, string> = fit.knownIssueTexts;
  // Three bands draw k to scale, as their masses are parameters.
  const schematic =
    bands === undefined &&
    (configuration === undefined || parameterization === "explicit_fermi_v1");
  const wavevector = diagram?.wavevector_nm_inv ?? [];
  const first = wavevector[0];
  const last = wavevector.at(-1);
  const notes = (diagram?.known_issues ?? []).map((id) => {
    const issue = mode?.known_issues.find((item) => item.id === id);
    const severity = fit.issueSeverity[issue?.severity ?? "unreliable"];
    const said = issueTexts[`known_issue.${id}`] ?? fit.knownIssueOther;
    return `${severity}: ${said}`;
  });
  if (diagram?.reference_mass_assumed === true) {
    notes.unshift(text.diagramReferenceMass);
  }
  return {
    ...NO_CHART,
    yAxisTitle: text.axes.energy(energy.unit),
    yLimit: energyLimit(energy),
    description: text.diagramDescription,
    empty: null,
    xAxis: {
      title: schematic ? text.wavevectorAxis : text.wavevectorWithUnit("nm⁻¹"),
      scale: !schematic,
      span: first === undefined || last === undefined ? [-2, 2] : [first, last],
    },
    // Each name comes from the server, so a model with other bands needs no change here.
    curves: Object.entries(diagram?.curves ?? {})
      .filter(
        ([name]) =>
          parameterization !== "explicit_fermi_v1" ||
          !name.startsWith("fermi_energy_") ||
          name === "fermi_energy_k",
      )
      .map(([name, values]) => ({
        id: name,
        label:
          bands !== undefined
            ? compositionBandLabel(name, bands, labels)
            : configuration &&
                (name === "band_1_energy_k" || name === "band_2_energy_k")
              ? STRINGS.explicitDpb.bandLabel(
                  name === "band_1_energy_k" ? 1 : 2,
                  configuration
                    .split("_")
                    .at(name === "band_1_energy_k" ? 0 : 1)
                    ?.toUpperCase() ?? "",
                )
              : (labels[name] ?? name),
        temperatureK: wavevector,
        values: energies(values, energy),
        dashed: name.startsWith("fermi_energy"),
        // Each band in the colour of its Model card, whatever order the server sends them in.
        ...curveColorOf(name),
      })),
    note: notes.join(" "),
  };
}

function baseChartTabView(
  tab: ChartTab,
  mode: FitModeDescription | undefined,
  state: ViewState,
  measured: CalcResponse | null,
  derived: CalcResponse | null,
  diagram: BandDiagramResponse | null = null,
): ChartTabView {
  switch (tab) {
    case "band_diagram":
      return bandDiagramView(
        mode,
        diagram,
        state.energy,
        state.bandConfiguration,
        state.parameterization,
        state.bands,
      );
    case "conductivity":
      return conductivityView(mode, state, measured, derived);
    case "thermal_conductivity":
      return thermalConductivityView(mode, derived);
    case "bipolar_thermal_conductivity":
      return bipolarThermalConductivityView(mode, derived);
    case "lorenz_number":
      return lorenzView(mode, derived, state.bands);
    case "carrier_concentration":
      return carrierConcentrationView(mode, derived, state.bands);
    case "chemical_potential":
      return chemicalPotentialView(mode, state, derived);
    case "bands":
      return bandsView(mode, measured, derived, state.bands);
    case "seebeck":
    case "resistivity":
    case "hall":
      return quantityView(tab, mode, state, measured);
    default: {
      // A new tab must have its case above, which this makes the compiler check.
      const unknown: never = tab;
      throw new Error(`No view for the tab ${String(unknown)}`);
    }
  }
}

function outsideFitRange(
  temperatures: readonly number[],
  fitRange: ViewState["fitRange"],
): boolean {
  return (
    fitRange != null &&
    temperatures.length > 0 &&
    temperatures.every(
      (temperatureK) =>
        temperatureK < fitRange.minK || temperatureK > fitRange.maxK,
    )
  );
}

/** Availability follows the same selected curves on every chart consumer. */
export function chartTabView(
  ...[tab, mode, state, measured, derived, diagram]: Parameters<
    typeof baseChartTabView
  >
): ChartTabView {
  const view = baseChartTabView(tab, mode, state, measured, derived, diagram);
  if (view.empty !== null) return view;
  const notes = [
    ...(beyondSpan(view) ? [text.beyondSpan] : []),
    ...[measured, derived].flatMap((result) =>
      (result?.issues ?? []).flatMap((issue) => {
        const curve = view.curves.find(({ id }) => id === issue.quantity);
        // A gap wholly outside the fit range, such as the 1 K end, needs no
        // note: the fit and RMSE do not use those temperatures.
        return issue.scope !== "curve" ||
          curve === undefined ||
          outsideFitRange(issue.temperature_k, state.fitRange)
          ? []
          : [
              [
                STRINGS.calculation.curveUnavailable(
                  curve.label === text.model ? view.yAxisTitle : curve.label,
                  issueTemperatures(issue.temperature_k),
                ),
                issueReason(issue.code),
              ].join(" "),
            ];
      }),
    ),
  ];
  return notes.length === 0
    ? view
    : {
        ...view,
        note: [view.note, ...notes].filter((note) => note !== null).join(" "),
      };
}
