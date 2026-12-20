import {
  bandColor,
  bandOfCurve,
  type CompositionBand,
  coreToDisplay,
  FERMI_COLOR,
  FIT_MODEL_STRINGS,
  parameterValues,
  shownValue,
} from "@entities/fit-model/@x/session";
import { PLAUSIBLE } from "@entities/measurement/@x/session";
import type { Quantity, Schema } from "@shared/api";
import type {
  ChartCurve,
  ChartMeasurements,
  CurveColor,
  ReferenceLine,
  YLimit,
} from "@shared/ui/transport-chart";

import { SESSION_STRINGS } from "../config/strings";
import type { ChartTab, SessionState } from "../model/store";
import { issueReason, issueTemperatures } from "./calc-issues";

const { chart: text } = SESSION_STRINGS;

export const CHART_TABS: readonly ChartTab[] = [
  "seebeck",
  "conductivity",
  "resistivity",
  "hall",
  "power_factor",
  "chemical_potential",
  "thermal_conductivity",
  "bipolar_thermal_conductivity",
  "lorenz_number",
  "bands",
  "carrier_concentration",
  "hall_mobility",
  "weighted_mobility",
  "pisarenko",
  "jonker",
  "band_diagram",
];

export const SWEEP_TABS: readonly ChartTab[] = ["pisarenko", "jonker"];

export const PAIRED_POINT_TABS: readonly ChartTab[] = [
  "power_factor",
  "hall_mobility",
  "weighted_mobility",
];

/** The scattering laws the mobilities are defined for, as the core takes them. */
const MOBILITY_SCATTERING: readonly string[] = ["acPh", "dis", "acPhDis"];

export const kindTakesScattering = (
  kind: DerivedKind | null,
  scattering: string | null | undefined,
): boolean =>
  (kind !== "hall_mobility" && kind !== "weighted_mobility") ||
  scattering == null ||
  MOBILITY_SCATTERING.includes(scattering);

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
 * - μ: ±15 eV, past the widest exploration bounds of E_F and the band offsets. E(k) uses it only
 *   until the server's energy window for the diagram arrives.
 * - S²σ: 0–10⁴ µW/(cm·K²), about 50 times the largest power factors reported (~200 µW/(cm·K²)).
 * - μ_H, μ_d and μ_w: up to 10⁶ cm²/(V·s), past the largest bulk mobilities measured (pure Ge
 *   and GaAs at low temperature); no lower end, as on the log axis of |n|.
 * A curve wholly beyond its span says so on its chart.
 */
const DERIVED_LIMITS = {
  thermal: { min: 0, max: 1e4 },
  lorenz: { min: 0, max: 5 },
  carriers: { min: 0, max: 1e27 },
  powerFactor: { min: 0, max: 1e4 },
  mobility: { min: 0, max: 1e6 },
} as const satisfies Record<string, YLimit>;
const ENERGY_LIMIT_EV = 15;
// eV per kelvin, the Boltzmann constant, to put the energy limit in the chart's unit.
const BOLTZMANN_EV_PER_K = 8.617333262145179e-5;

const energyLimit = (energy: EnergyDisplay): YLimit => {
  const span = (ENERGY_LIMIT_EV / BOLTZMANN_EV_PER_K) * energy.per_kelvin;

  return { min: -span, max: span };
};

const beyondSpan = (view: ChartTabView): boolean => {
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
};

export const quantityChart = (
  quantity: Quantity,
): {
  curve: string;
  factor: number;
  axis: string;
} => {
  return QUANTITY_TABS[quantity];
};

export const quantityCurve = (quantity: Quantity): string =>
  QUANTITY_TABS[quantity].curve;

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
const POWER_FACTOR = "power_factor_w_per_m_k2";
const HALL_MOBILITY = "hall_mobility_cm2_per_v_s";
const SNYDER_MOBILITY = "weighted_mobility_snyder_cm2_per_v_s";
const BAND_CURVE_COLORS = ["orange", "teal", "purple"] as const;
// µW/(cm·K²) per W/(m·K²).
const POWER_FACTOR_FACTOR = 1e4;

type CurveKind = Schema<"FitModeResponse">["curves"][number]["kind"];

export const DERIVED_KINDS_ASKED = [
  "chemical_potential",
  "seebeck_by_band",
  "electrical_conductivity",
  "thermal_conductivity",
  "carrier_concentration_by_band",
  "lorenz_number",
  "power_factor",
  "hall_mobility",
  "weighted_mobility",
] as const;
export type DerivedKind = (typeof DERIVED_KINDS_ASKED)[number];
export const CHART_ONLY_KINDS: readonly DerivedKind[] = [
  "power_factor",
  "hall_mobility",
  "weighted_mobility",
];

const DERIVED_KINDS: Partial<Record<ChartTab, DerivedKind>> = {
  chemical_potential: "chemical_potential",
  bands: "seebeck_by_band",
  conductivity: "electrical_conductivity",
  thermal_conductivity: "thermal_conductivity",
  // κ_bip comes with κ_e in the same answer.
  bipolar_thermal_conductivity: "thermal_conductivity",
  carrier_concentration: "carrier_concentration_by_band",
  lorenz_number: "lorenz_number",
  power_factor: "power_factor",
  hall_mobility: "hall_mobility",
  weighted_mobility: "weighted_mobility",
};

const availabilityOf = (mode: Schema<"FitModeResponse">, kind: CurveKind) =>
  mode.curves.find((curve) => curve.kind === kind);

export const derivedKind = (
  tab: ChartTab,
  mode: Schema<"FitModeResponse"> | undefined,
): DerivedKind | null => {
  const kind = DERIVED_KINDS[tab];

  return kind !== undefined &&
    mode !== undefined &&
    availabilityOf(mode, kind)?.available === true
    ? kind
    : null;
};

export const drawsMeasuredCurves = (
  tab: ChartTab,
  mode: Schema<"FitModeResponse"> | undefined,
  data: SessionState["data"],
): boolean => {
  if (tab === "bands") {
    return derivedKind(tab, mode) !== null;
  }

  if (tab === "conductivity" || PAIRED_POINT_TABS.includes(tab)) {
    return (
      derivedKind(tab, mode) !== null &&
      data.resistivity !== undefined &&
      mode?.quantities.includes("resistivity") === true
    );
  }

  return isQuantityTab(tab) && mode?.quantities.includes(tab) === true;
};

export const isQuantityTab = (tab: ChartTab): tab is Quantity =>
  tab in QUANTITY_TABS;

/** From `band_2_edge` in the description, so no model's parameter name is written here. */
const band2EdgeParameter = (mode: Schema<"FitModeResponse"> | undefined) => {
  const name = mode?.band_2_edge;

  return name == null
    ? undefined
    : mode?.parameters.find((parameter) => parameter.name === name);
};

const band2EdgeK = (
  mode: Schema<"FitModeResponse"> | undefined,
  parameters: SessionState["parameters"],
): number | undefined => {
  const edge = band2EdgeParameter(mode);

  return mode === undefined || edge === undefined
    ? undefined
    : parameterValues(mode, parameters[mode.id])[edge.name];
};

export const band2EdgeShown = (
  mode: Schema<"FitModeResponse"> | undefined,
  parameters: SessionState["parameters"],
): number | undefined => {
  const edge = band2EdgeParameter(mode);
  const value = band2EdgeK(mode, parameters);

  return edge === undefined || value === undefined
    ? undefined
    : shownValue(edge, coreToDisplay(edge, value));
};

/** Relative to band 1, in K, for that tab only: band 1 at 0, bands 2 and 3 at their offsets. */
export const compositionEdgesForTab = (
  tab: ChartTab,
  mode: Schema<"FitModeResponse"> | undefined,
  parameters: SessionState["parameters"],
): number[] | undefined => {
  if (tab !== "chemical_potential" || mode === undefined) return undefined;
  const values = parameterValues(mode, parameters[mode.id]);
  const second = values["b2.edge_offset_k"];
  const third = values["b3.edge_offset_k"];

  if (second === undefined) return undefined;

  return third === undefined ? [0, second] : [0, second, third];
};

/** E_g for the line on μ, and for that tab only, so that other tabs do not follow its value. */
export const bandGapForTab = (
  tab: ChartTab,
  mode: Schema<"FitModeResponse"> | undefined,
  parameters: SessionState["parameters"],
): number | undefined =>
  tab === "chemical_potential" ? band2EdgeK(mode, parameters) : undefined;

const scaled = (
  values: readonly (number | null)[],
  factor: number,
): (number | null)[] =>
  factor === 1
    ? [...values]
    : values.map((value) => (value === null ? null : value * factor));

interface EmptyState {
  title: string;
  text: string;
}

export interface ChartTabView {
  empty: EmptyState | null;
  yLimit?: YLimit | null;
  curves: ChartCurve[];
  measurements: ChartMeasurements | null;
  interpolated: ChartMeasurements | null;
  referenceLines: ReferenceLine[];
  yAxisTitle: string;
  description: string;
  note: string | null;
  yAxisLog?: boolean;
  xAxis?: {
    title: string;
    scale: boolean;
    span: readonly [number, number] | null;
    log?: boolean;
  };
}

const NO_CHART = {
  curves: [],
  measurements: null,
  interpolated: null,
  referenceLines: [],
  note: null,
};

export type EnergyDisplay = Schema<"ModelsResponse">["energy_display"];

/** In K as the core has them, until the descriptions come. */
export const ENERGY_IN_K: EnergyDisplay = { unit: "K", per_kelvin: 1 };

type ViewState = Pick<SessionState, "data" | "interpolation"> & {
  temperatureRangeSet?: boolean;
  fitRange?: { minK: number; maxK: number } | null;
  bandGapK?: number | undefined;
  bandConfiguration?: SessionState["selection"]["bandConfiguration"];
  parameterization?:
    SessionState["selection"]["parameterization"] | "band_composition_v1";
  bands?: readonly CompositionBand[];
  /** Relative to band 1, in K. */
  bandEdgesK?: readonly number[];
  energy: EnergyDisplay;
  scattering?: string | null | undefined;
  sweepTemperatureK?: number;
};

const energies = (
  values: readonly (number | null)[],
  energy: EnergyDisplay,
): (number | null)[] => scaled(values, energy.per_kelvin);

const curveOf = (
  result: Schema<"CalcResponse"> | null,
  name: string,
  factor: number,
  label: string,
  style: Pick<ChartCurve, "color" | "dashed" | "dotted"> = {},
): ChartCurve[] => {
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
};

const quantityView = (
  quantity: Quantity,
  mode: Schema<"FitModeResponse"> | undefined,
  state: ViewState,
  measured: Schema<"CalcResponse"> | null,
): ChartTabView => {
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

  if (entry === undefined && mode === undefined) {
    // The descriptions are still loading, or failed: no reason to say the mode lacks it.
    return { ...NO_CHART, ...base, empty: text.modelLoading };
  }

  if (
    entry === undefined &&
    inMode &&
    (mode?.disabled === true || state.temperatureRangeSet === false)
  ) {
    return { ...NO_CHART, ...base, empty: text.noModelCurve };
  }

  if (entry === undefined && !inMode) {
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
    curves: inMode ? curveOf(measured, curve, factor, text.model) : [],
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
    note: !inMode
      ? words.notInMode
      : fromSigma
        ? text.resistivityFromSigmaNote
        : null,
  };
};

const unavailable = (
  mode: Schema<"FitModeResponse"> | undefined,
  kind: CurveKind,
): EmptyState => {
  const reason = mode === undefined ? null : availabilityOf(mode, kind)?.reason;
  const known: Record<string, EmptyState | undefined> = text.unavailable;

  return (reason != null ? known[reason] : undefined) ?? text.notInThisMode;
};

const chemicalPotentialView = (
  mode: Schema<"FitModeResponse"> | undefined,
  state: ViewState,
  derived: Schema<"CalcResponse"> | null,
): ChartTabView => {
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
              FIT_MODEL_STRINGS.composition.types[band.type],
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
};

// σ's points are 1/ρ of the ρ data, which the server calculates with the measured curves.
const conductivityView = (
  mode: Schema<"FitModeResponse"> | undefined,
  state: ViewState,
  measured: Schema<"CalcResponse"> | null,
  derived: Schema<"CalcResponse"> | null,
): ChartTabView => {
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
};

const pointsSource = (
  temperatureK: readonly number[],
  state: ViewState,
): "measured" | "interpolated" | null => {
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
};

const derivedView = (
  tab: ChartTab,
  mode: Schema<"FitModeResponse"> | undefined,
  derived: Schema<"CalcResponse"> | null,
  shown: {
    curves: (result: Schema<"CalcResponse"> | null) => ChartCurve[];
    yAxisTitle: string;
    description: string;
    note: string | null;
    referenceLines?: (result: Schema<"CalcResponse"> | null) => ReferenceLine[];
    yAxisLog?: boolean;
    yLimit?: YLimit;
  },
): ChartTabView => {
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
};

/** A limit from the server, such as L: a line when constant, else a curve (a Kane band's L(T)). */
const referenceOf = (
  result: Schema<"CalcResponse"> | null,
  name: string,
  factor: number,
  label: string,
  labelBelow = false,
): ReferenceLine[] => {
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
};

const thermalConductivityView = (
  mode: Schema<"FitModeResponse"> | undefined,
  derived: Schema<"CalcResponse"> | null,
): ChartTabView =>
  derivedView("thermal_conductivity", mode, derived, {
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

const bipolarThermalConductivityView = (
  mode: Schema<"FitModeResponse"> | undefined,
  derived: Schema<"CalcResponse"> | null,
): ChartTabView => {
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
};

const bandName = (
  bands: readonly CompositionBand[] | undefined,
  index: number,
  otherwise: string,
  name: (band: number, kind: string) => string = text.compositionBand,
): string => {
  const band = bands?.[index - 1];

  return band === undefined
    ? otherwise
    : name(index, FIT_MODEL_STRINGS.composition.types[band.type]);
};

const lorenzView = (
  mode: Schema<"FitModeResponse"> | undefined,
  derived: Schema<"CalcResponse"> | null,
  bandsOf?: readonly CompositionBand[],
): ChartTabView => {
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
};

/** Magnitude for a log axis: the core gives electron densities positive, holes negative. */
const carrierMagnitude = (
  result: Schema<"CalcResponse"> | null,
  name: string,
  band: string,
  color: CurveColor,
): ChartCurve[] => {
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
};

// Without R_H data, the core sizes n with m₁ = 1, and the description marks the curve relative.
const carrierConcentrationView = (
  mode: Schema<"FitModeResponse"> | undefined,
  derived: Schema<"CalcResponse"> | null,
  bandsOf?: readonly CompositionBand[],
): ChartTabView => {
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
};

const bandsView = (
  mode: Schema<"FitModeResponse"> | undefined,
  measured: Schema<"CalcResponse"> | null,
  derived: Schema<"CalcResponse"> | null,
  bandsOf?: readonly CompositionBand[],
): ChartTabView => {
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
};

const compositionBandLabel = (
  name: string,
  bands: readonly CompositionBand[],
  labels: Record<string, string>,
): string => {
  const index = /^band_(\d+)_energy_k$/.exec(name)?.[1];
  const band = index === undefined ? undefined : bands[Number(index) - 1];

  return band === undefined || index === undefined
    ? (labels[name] ?? name)
    : FIT_MODEL_STRINGS.explicitDpb.bandLabel(
        Number(index),
        FIT_MODEL_STRINGS.composition.types[band.type],
      );
};

const curveColorOf = (name: string): Pick<ChartCurve, "color"> => {
  const band = bandOfCurve(name);

  if (band !== null) return { color: bandColor(band) };

  return name.startsWith("fermi_energy") ? { color: FERMI_COLOR } : {};
};

/** What a tab shows, from the answers and session. It calculates nothing but units. */
const bandDiagramView = (
  mode: Schema<"FitModeResponse"> | undefined,
  diagram: Schema<"BandDiagramResponse"> | null,
  energy: EnergyDisplay,
  configuration?: SessionState["selection"]["bandConfiguration"],
  parameterization?: ViewState["parameterization"],
  bands?: readonly CompositionBand[],
): ChartTabView => {
  const { fit } = SESSION_STRINGS;
  const labels: Record<string, string> = text.diagramCurves;
  const issueTexts: Record<string, string> = fit.knownIssueTexts;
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
  // The server's window keeps the bands and E_F in view (diagram_window.py); curves past it are cut.
  const [low, high] =
    diagram === null ? [] : energies(diagram.energy_window_k, energy);

  return {
    ...NO_CHART,
    yAxisTitle: text.axes.energy(energy.unit),
    yLimit:
      low == null || high == null
        ? energyLimit(energy)
        : { min: Math.min(low, high), max: Math.max(low, high) },
    description: text.diagramDescription,
    empty: null,
    // A sketch of how the bands sit against each other: k carries no numbers in any model.
    xAxis: {
      title: text.wavevectorAxis,
      scale: false,
      span: first === undefined || last === undefined ? [-2, 2] : [first, last],
    },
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
              ? FIT_MODEL_STRINGS.explicitDpb.bandLabel(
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
        ...curveColorOf(name),
      })),
    note: notes.join(" "),
  };
};

const pairedPoints = (
  measured: Schema<"CalcResponse"> | null,
  name: string,
  factor: number,
  label: string,
  state: ViewState,
): ChartMeasurements | null => {
  const answer = measured?.measured_points?.[name];

  if (answer === undefined) return null;

  if (pointsSource(answer.temperature_k, state) === null) return null;

  return {
    label,
    temperatureK: answer.temperature_k,
    values: scaled(answer.values, factor),
  };
};

/** The note of paired points whose S or R_H the core interpolated onto the ρ temperatures. */
const pairedNote = (
  measured: Schema<"CalcResponse"> | null,
  name: string,
  quantity: "seebeck" | "hall",
  state: ViewState,
): string | null => {
  const answer = measured?.measured_points?.[name];

  // Interpolated data share one grid, so nothing more is interpolated to pair them.
  if (
    answer === undefined ||
    state.interpolation.enabled ||
    pointsSource(answer.temperature_k, state) === null
  ) {
    return null;
  }
  const grid = state.data[quantity]?.measurement.temperature_k;

  if (grid === undefined) return null;

  return answer.temperature_k.every((temperature) => grid.includes(temperature))
    ? null
    : text.pairedInterpolated[quantity];
};

const bandCurves = (
  result: Schema<"CalcResponse"> | null,
  nameOf: (band: number) => string,
  labelOf: (band: string) => string,
  bandsOf: readonly CompositionBand[] | undefined,
  style: Pick<ChartCurve, "dashed" | "dotted">,
): ChartCurve[] => {
  const defaults = [text.band1, text.band2, text.band3];

  return BAND_CURVE_COLORS.flatMap((color, index) =>
    curveOf(
      result,
      nameOf(index + 1),
      1,
      labelOf(bandName(bandsOf, index + 1, defaults[index] ?? "")),
      { color, ...style },
    ),
  );
};

const mobilityScatteringEmpty = (state: ViewState): EmptyState | null =>
  state.scattering != null && !MOBILITY_SCATTERING.includes(state.scattering)
    ? text.mobilityScattering
    : null;

const powerFactorView = (
  mode: Schema<"FitModeResponse"> | undefined,
  state: ViewState,
  measured: Schema<"CalcResponse"> | null,
  derived: Schema<"CalcResponse"> | null,
): ChartTabView => {
  const view = derivedView("power_factor", mode, derived, {
    curves: (result) =>
      curveOf(result, POWER_FACTOR, POWER_FACTOR_FACTOR, text.model, {
        color: "blue",
      }),
    yAxisTitle: text.axes.powerFactor,
    yLimit: DERIVED_LIMITS.powerFactor,
    description: text.powerFactorDescription,
    note: null,
  });

  return view.empty !== null
    ? view
    : {
        ...view,
        measurements: pairedPoints(
          measured,
          POWER_FACTOR,
          POWER_FACTOR_FACTOR,
          text.powerFactorPoints,
          state,
        ),
        note: pairedNote(measured, POWER_FACTOR, "seebeck", state),
      };
};

const hallMobilityView = (
  mode: Schema<"FitModeResponse"> | undefined,
  state: ViewState,
  measured: Schema<"CalcResponse"> | null,
  derived: Schema<"CalcResponse"> | null,
): ChartTabView => {
  const view = derivedView("hall_mobility", mode, derived, {
    curves: (result) => [
      ...curveOf(result, HALL_MOBILITY, 1, text.hallMobilityModel, {
        color: "blue",
      }),
      ...bandCurves(
        result,
        (band) => `drift_mobility_band_${String(band)}_cm2_per_v_s`,
        text.driftMobility,
        state.bands,
        { dashed: true },
      ),
      ...bandCurves(
        result,
        (band) => `phonon_mobility_band_${String(band)}_cm2_per_v_s`,
        text.phononMobility,
        state.bands,
        { dotted: true },
      ),
      ...bandCurves(
        result,
        (band) => `disorder_mobility_band_${String(band)}_cm2_per_v_s`,
        text.disorderMobility,
        state.bands,
        { dotted: true },
      ),
    ],
    yAxisLog: true,
    yAxisTitle: text.axes.mobility,
    yLimit: DERIVED_LIMITS.mobility,
    description: text.hallMobilityDescription,
    note: null,
  });
  const scattering = mobilityScatteringEmpty(state);

  if (view.empty === null && scattering !== null) {
    return { ...view, curves: [], note: null, empty: scattering };
  }

  return view.empty !== null
    ? view
    : {
        ...view,
        measurements: pairedPoints(
          measured,
          HALL_MOBILITY,
          1,
          text.hallMobilityPoints,
          state,
        ),
        note: pairedNote(measured, HALL_MOBILITY, "hall", state),
      };
};

const weightedMobilityView = (
  mode: Schema<"FitModeResponse"> | undefined,
  state: ViewState,
  measured: Schema<"CalcResponse"> | null,
  derived: Schema<"CalcResponse"> | null,
): ChartTabView => {
  const view = derivedView("weighted_mobility", mode, derived, {
    curves: (result) =>
      bandCurves(
        result,
        (band) => `weighted_mobility_band_${String(band)}_cm2_per_v_s`,
        (band) => band,
        state.bands,
        { dashed: true },
      ),
    referenceLines: (result) =>
      referenceOf(result, SNYDER_MOBILITY, 1, text.weightedMobilitySnyder),
    yAxisLog: true,
    yAxisTitle: text.axes.weightedMobility,
    yLimit: DERIVED_LIMITS.mobility,
    description: text.weightedMobilityDescription,
    note: null,
  });
  const scattering = mobilityScatteringEmpty(state);

  if (view.empty === null && scattering !== null) {
    return {
      ...view,
      curves: [],
      referenceLines: [],
      note: null,
      empty: scattering,
    };
  }

  if (view.empty !== null) return view;
  const measurements = pairedPoints(
    measured,
    SNYDER_MOBILITY,
    1,
    text.weightedMobilityPoints,
    state,
  );

  return {
    ...view,
    measurements,
    note: pairedNote(measured, SNYDER_MOBILITY, "seebeck", state),
    referenceLines: view.referenceLines.map((line) =>
      clippedBelow(
        line.curve === undefined ? line : { ...line, inLegend: true },
        [...view.curves, ...(measurements ? [measurements] : [])],
      ),
    ),
  };
};

/** Cut below the other curves on a log axis, so it does not stretch the axis; drawing only. */
const clippedBelow = (
  line: ReferenceLine,
  others: readonly { values: readonly (number | null)[] }[],
): ReferenceLine => {
  const shown = others
    .flatMap(({ values }) => values)
    .filter((value): value is number => value !== null && value > 0);

  if (line.curve === undefined || shown.length === 0) return line;
  // Within the padding the log axis keeps below its lowest value, so that the label shows.
  const floor = Math.min(...shown) / 1.5;
  const values = line.curve.values.map((value) =>
    value !== null && value >= floor ? value : null,
  );
  const last = values.findLast((value) => value !== null);

  return last == null
    ? line
    : { ...line, value: last, curve: { ...line.curve, values } };
};

const pairs = (
  x: readonly (number | null)[] | undefined,
  y: readonly (number | null)[] | undefined,
  yFactor: number,
): { x: number[]; y: (number | null)[] } => {
  const xs: number[] = [];
  const ys: (number | null)[] = [];
  (x ?? []).forEach((value, index) => {
    const other = y?.[index];

    if (
      value !== null &&
      Number.isFinite(value) &&
      value > 0 &&
      other !== null &&
      other !== undefined &&
      Number.isFinite(other)
    ) {
      xs.push(value);
      ys.push(other * yFactor);
    }
  });

  return { x: xs, y: ys };
};

/** Pisarenko (x = n_H) or Jonker (x = σ): S against the doping at one temperature. */
const sweepView = (
  tab: "pisarenko" | "jonker",
  mode: Schema<"FitModeResponse"> | undefined,
  state: ViewState,
  sweep: Schema<"DopingSweepResponse"> | null,
): ChartTabView => {
  const pisarenko = tab === "pisarenko";
  // The answer's own temperature, so that a label never disagrees with the curve it names.
  const temperatureK = sweep?.temperature_k ?? state.sweepTemperatureK ?? 300;
  const shownT = String(temperatureK);
  const xName = pisarenko
    ? "hall_concentration_per_cm3"
    : "electrical_conductivity_s_per_m";
  const base = {
    yAxisTitle: text.axes.seebeck,
    description: pisarenko
      ? text.pisarenkoDescription(shownT)
      : text.jonkerDescription(shownT),
    yLimit: Y_LIMITS.seebeck,
  };
  const needed = pisarenko ? "hall" : "resistivity";

  if (mode === undefined) {
    return { ...NO_CHART, ...base, empty: text.modelLoading };
  }

  if (!mode.quantities.includes(needed)) {
    const known: Record<string, EmptyState | undefined> = text.unavailable;

    return {
      ...NO_CHART,
      ...base,
      empty:
        known[pisarenko ? "needs_hall" : "needs_resistivity"] ??
        text.notInThisMode,
    };
  }
  const { factor } = QUANTITY_TABS.seebeck;
  const model = pairs(
    sweep?.curves[xName],
    sweep?.curves.seebeck_v_per_k,
    factor,
  );
  const spbX = pisarenko
    ? sweep?.spb.spb_hall_concentration_per_cm3
    : sweep?.spb.spb_electrical_conductivity_s_per_m;
  const spbAll = pairs(spbX, sweep?.spb.spb_seebeck_v_per_k, factor);
  // The SPB curve over the span of the model's only, so that it does not stretch the axes.
  const low = Math.min(...model.x);
  const high = Math.max(...model.x);
  const spb = { x: [] as number[], y: [] as (number | null)[] };
  spbAll.x.forEach((value, index) => {
    if (value >= low && value <= high) {
      spb.x.push(value);
      spb.y.push(spbAll.y[index] ?? null);
    }
  });
  const point = sweep?.point;
  const pointX = pisarenko
    ? point?.hall_concentration_per_cm3
    : point?.electrical_conductivity_s_per_m;
  const pointS = point?.seebeck_v_per_k;
  const measurements =
    pointX != null && pointS != null && pointX > 0
      ? {
          label: text.sweepPoint(shownT),
          temperatureK: [pointX],
          values: [pointS * factor],
        }
      : null;
  const xs = [...model.x, ...(measurements?.temperatureK ?? [])];
  const span: readonly [number, number] | null =
    xs.length === 0 ? null : [Math.min(...xs) / 1.5, Math.max(...xs) * 1.5];
  const firstSpb = spb.y[0];
  const outsideFit =
    state.fitRange != null &&
    (temperatureK < state.fitRange.minK || temperatureK > state.fitRange.maxK);
  const noPoint = measurements === null && Object.keys(state.data).length > 0;
  const notes = [
    ...(outsideFit ? [text.sweepOutsideFit] : []),
    ...(noPoint && sweep !== null ? [text.sweepNoPoint(shownT)] : []),
  ];
  const note = notes.length === 0 ? null : notes.join(" ");

  return {
    ...NO_CHART,
    ...base,
    empty: null,
    curves:
      model.x.length === 0
        ? []
        : [
            {
              id: `${tab}_seebeck_v_per_k`,
              label: text.sweepModel,
              temperatureK: model.x,
              values: model.y,
              color: "blue",
            },
          ],
    referenceLines:
      spb.x.length === 0 || firstSpb == null
        ? []
        : [
            {
              value: firstSpb,
              inLegend: true,
              label: text.sweepSpb(sweep?.spb_band ?? 1),
              curve: { temperatureK: spb.x, values: spb.y },
            },
          ],
    measurements,
    xAxis: {
      title: pisarenko ? text.axes.hallDensity : text.axes.conductivityLog,
      scale: true,
      span,
      log: true,
    },
    note,
  };
};

const baseChartTabView = (
  tab: ChartTab,
  mode: Schema<"FitModeResponse"> | undefined,
  state: ViewState,
  measured: Schema<"CalcResponse"> | null,
  derived: Schema<"CalcResponse"> | null,
  diagram: Schema<"BandDiagramResponse"> | null = null,
  sweep: Schema<"DopingSweepResponse"> | null = null,
): ChartTabView => {
  switch (tab) {
    case "power_factor":
      return powerFactorView(mode, state, measured, derived);
    case "hall_mobility":
      return hallMobilityView(mode, state, measured, derived);
    case "weighted_mobility":
      return weightedMobilityView(mode, state, measured, derived);
    case "pisarenko":
    case "jonker":
      return sweepView(tab, mode, state, sweep);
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
};

const outsideFitRange = (
  temperatures: readonly number[],
  fitRange: ViewState["fitRange"],
): boolean =>
  fitRange != null &&
  temperatures.length > 0 &&
  temperatures.every(
    (temperatureK) =>
      temperatureK < fitRange.minK || temperatureK > fitRange.maxK,
  );

export const chartTabView = (
  ...[tab, mode, state, measured, derived, diagram, sweep]: Parameters<
    typeof baseChartTabView
  >
): ChartTabView => {
  const view = baseChartTabView(
    tab,
    mode,
    state,
    measured,
    derived,
    diagram,
    sweep,
  );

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
                SESSION_STRINGS.calculation.curveUnavailable(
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
};
