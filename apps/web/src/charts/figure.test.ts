// @vitest-environment node
import type { Shape } from "plotly.js";
import { describe, expect, test } from "vitest";

import {
  buildFigure,
  hasCurveBeyond,
  type ChartTheme,
  type FigureInput,
} from "@/charts/figure";

const THEME: ChartTheme = {
  background: "bg",
  grid: "grid",
  axis: "axis",
  tickText: "tick",
  titleText: "title",
  outsideRange: "outside",
  measurement: "in",
  measurementOutside: "out",
  curves: { blue: "b", orange: "o", teal: "t", purple: "p" },
  fontFamily: "font",
};
const INPUT: FigureInput = {
  curves: [],
  measurements: null,
  fitRange: null,
  referenceLines: [],
  xAxisTitle: "T, K",
  yAxisTitle: "S",
};

function shapes(input: Partial<FigureInput>): Partial<Shape>[] {
  return buildFigure({ ...INPUT, ...input }, THEME).layout.shapes ?? [];
}

test("small values on the y axis have no SI letter next to the unit", () => {
  expect(buildFigure(INPUT, THEME).layout.yaxis?.exponentformat).toBe("e");
});

test("a log y axis takes powers of ten and no linear ticks", () => {
  const curve = {
    id: "n",
    label: "n",
    temperatureK: [100, 200],
    values: [1e16, 1e19],
  };
  const { yaxis } = buildFigure(
    { ...INPUT, curves: [curve], yAxisLog: true },
    THEME,
  ).layout;
  expect(yaxis?.type).toBe("log");
  expect(yaxis?.exponentformat).toBe("power");
  expect(yaxis?.dtick).toBeUndefined();
  // In decades, padded; a tail towards zero is cut 7 decades below the top.
  const [low, high] = yaxis?.range as [number, number];
  expect(low).toBeCloseTo(15.85, 2);
  expect(high).toBeCloseTo(19.15, 2);
  const tail = buildFigure(
    { ...INPUT, curves: [{ ...curve, values: [1e2, 1e19] }], yAxisLog: true },
    THEME,
  ).layout.yaxis?.range as [number, number];
  expect(tail[0]).toBeCloseTo(12 - 0.35, 2);
});

test("a log y axis keeps within its limit, as a linear one does", () => {
  const curve = {
    id: "n",
    label: "n",
    temperatureK: [100, 200],
    values: [1e20, 1e30],
  };
  const [, high] = buildFigure(
    {
      ...INPUT,
      curves: [curve],
      yAxisLog: true,
      yLimit: { min: 1e8, max: 1e24 },
    },
    THEME,
  ).layout.yaxis?.range as [number, number];
  // 10³⁰ cm⁻³ is cut at 10²⁴, plus the padding of the axis.
  expect(high).toBeLessThan(24.5);
});

test("uses the decimal comma of the rest of the app", () => {
  expect(buildFigure(INPUT, THEME).layout.separators).toBe(",");
});

describe("curves", () => {
  test("take colours in order, unless one is named, and keep their gaps", () => {
    const curve = {
      temperatureK: [100, 200],
      values: [1, null],
    };

    const { data } = buildFigure(
      {
        ...INPUT,
        curves: [
          { ...curve, id: "a", label: "A" },
          { ...curve, id: "b", label: "B", dashed: true },
          { ...curve, id: "c", label: "C", color: "blue" },
        ],
      },
      THEME,
    );

    expect(data).toMatchObject([
      {
        name: "A",
        y: [1, null],
        connectgaps: false,
        line: { color: "b", dash: "solid" },
      },
      { name: "B", line: { color: "o", dash: "dash" } },
      { name: "C", line: { color: "b" } },
    ]);
  });
});

describe("a curve beyond the fit range", () => {
  const curve = {
    id: "a",
    label: "A",
    temperatureK: [1, 100, 200, 300, 400, 500],
    values: [0, 1, 2, 3, 4, 5],
  };

  test("is faded and thinner there, solid inside, and the two parts meet", () => {
    const { data } = buildFigure(
      { ...INPUT, curves: [curve], fitRange: { minK: 150, maxK: 450 } },
      THEME,
    );

    expect(data).toMatchObject([
      {
        name: "A",
        y: [0, 1, 2, null, 4, 5],
        opacity: 0.4,
        line: { color: "b", width: 1.5, dash: "solid" },
      },
      {
        name: "A",
        y: [null, null, 2, 3, 4, null],
        opacity: 1,
        line: { color: "b", width: 2, dash: "solid" },
      },
    ]);
  });

  test("keeps its dash and gaps, and a lone point inside gets a marker", () => {
    const { data } = buildFigure(
      {
        ...INPUT,
        curves: [{ ...curve, values: [null, 1, 2, 3, 4, 5], dashed: true }],
        fitRange: { minK: 250, maxK: 350 },
      },
      THEME,
    );

    expect(data).toMatchObject([
      { y: [null, 1, 2, 3, 4, 5], line: { dash: "dash" } },
      {
        mode: "lines+markers",
        y: [null, null, null, 3, null, null],
        marker: { size: [0, 0, 0, 6, 0, 0] },
      },
    ]);
  });

  test("the point that joins the parts gets no faded marker beside a gap", () => {
    const { data } = buildFigure(
      {
        ...INPUT,
        curves: [{ ...curve, values: [0, null, 2, 3, 4, 5] }],
        fitRange: { minK: 150, maxK: 450 },
      },
      THEME,
    );

    expect(data[0]).toMatchObject({
      y: [0, null, 2, null, 4, 5],
      marker: { size: [6, 0, 0, 0, 0, 0] },
    });
  });

  test("names its faded part for hover, and says when any curve reaches beyond", () => {
    const { data } = buildFigure(
      {
        ...INPUT,
        curves: [curve],
        fitRange: { minK: 150, maxK: 450 },
        outsideRangeLabel: "not fitted",
      },
      THEME,
    );

    expect(data.map((trace) => trace.name)).toEqual(["A, not fitted", "A"]);
    expect(hasCurveBeyond([curve], { minK: 150, maxK: 450 })).toBe(true);
    expect(hasCurveBeyond([curve], { minK: 1, maxK: 500 })).toBe(false);
    expect(hasCurveBeyond([curve], null)).toBe(false);
    // A gap beyond the range draws nothing there.
    expect(
      hasCurveBeyond([{ ...curve, values: [null, 1, 2, 3, 4, 5] }], {
        minK: 50,
        maxK: 500,
      }),
    ).toBe(false);
  });

  test("is one solid line when it lies within the fit range", () => {
    const { data } = buildFigure(
      { ...INPUT, curves: [curve], fitRange: { minK: 1, maxK: 500 } },
      THEME,
    );

    expect(data).toMatchObject([
      { y: [0, 1, 2, 3, 4, 5], opacity: 1, line: { width: 2 } },
    ]);
  });
});

describe("measurements", () => {
  const measurements = {
    label: "M",
    temperatureK: [100, 200, 300, 400],
    values: [1, 2, 3, 4],
  };

  test("are hollow, and grey outside the fit range, with its ends inside", () => {
    const { data } = buildFigure(
      { ...INPUT, measurements, fitRange: { minK: 200, maxK: 300 } },
      THEME,
    );

    expect(data[0]).toMatchObject({
      mode: "markers",
      cliponaxis: false,
      marker: {
        color: "bg",
        line: { color: ["out", "in", "in", "out"] },
      },
    });
  });

  test("are all dark with no fit range, and lie below the curves", () => {
    const { data } = buildFigure(
      {
        ...INPUT,
        measurements,
        curves: [{ id: "a", label: "A", temperatureK: [100], values: [1] }],
      },
      THEME,
    );

    expect(data).toMatchObject([
      {
        mode: "markers",
        marker: { line: { color: ["in", "in", "in", "in"] } },
      },
      { mode: "lines+markers" },
    ]);
  });
});

describe("the x axis", () => {
  const curve = (maxK: number) => ({
    id: "a",
    label: "A",
    temperatureK: [100, maxK],
    values: [1, 2],
  });

  test.each([
    [800, 800],
    [801, 900],
    [760, 800],
  ])("with data up to %d K, it ends at %d K", (dataK, axisK) => {
    const { layout } = buildFigure({ ...INPUT, curves: [curve(dataK)] }, THEME);

    expect(layout.xaxis?.range).toEqual([0, axisK]);
  });

  test("a very long curve does not overflow the stack", () => {
    const temperatureK = Array.from({ length: 300_000 }, (_, i) => i / 500);
    const values = temperatureK.map(() => 1);

    const { layout } = buildFigure(
      {
        ...INPUT,
        curves: [{ id: "a", label: "A", temperatureK, values }],
      },
      THEME,
    );

    expect(layout.xaxis?.range).toEqual([0, 600]);
  });

  test.each([
    ["only negative", [-100, -50]],
    ["not finite", [Number.NaN, Number.POSITIVE_INFINITY]],
  ])("with temperatures %s, it keeps the design's range", (_, temperatureK) => {
    const { layout } = buildFigure(
      {
        ...INPUT,
        curves: [
          {
            id: "a",
            label: "A",
            temperatureK,
            values: temperatureK.map(() => 1),
          },
        ],
      },
      THEME,
    );

    expect(layout.xaxis?.range).toEqual([0, 800]);
  });

  test("with no data, it has the design's range", () => {
    expect(buildFigure(INPUT, THEME).layout.xaxis?.range).toEqual([0, 800]);
  });

  test("a fit range past the data widens it, and a very wide one chooses its own ticks", () => {
    const wide = buildFigure(
      { ...INPUT, fitRange: { minK: 100, maxK: 5000 } },
      THEME,
    );
    const usual = buildFigure(INPUT, THEME);

    expect(wide.layout.xaxis?.range).toEqual([0, 5000]);
    expect(wide.layout.xaxis?.dtick).toBeUndefined();
    expect(usual.layout.xaxis?.dtick).toBe(100);
  });
});

describe("the y axis", () => {
  const axisFor = (values: (number | null)[]) =>
    buildFigure(
      {
        ...INPUT,
        curves: [
          {
            id: "a",
            label: "A",
            temperatureK: values.map((_, index) => index),
            values,
          },
        ],
      },
      THEME,
    ).layout.yaxis;

  test.each([
    ["S in µV/K", [5, 121], [0, 140], 20],
    ["a top on a tick, which gets room above it", [0, 120], [0, 140], 20],
    ["negative values", [-207, -12], [-250, 0], 50],
    ["both signs", [-30, 45], [-40, 60], 20],
    ["one value", [50, 50], [50, 60], 10],
    ["zero alone", [0, 0], [0, 0.2], 0.2],
  ])("with %s", (_, values, range, dtick) => {
    const axis = axisFor(values);

    expect(axis?.range).toEqual(range);
    expect(axis?.dtick).toBe(dtick);
    expect(axis?.tick0).toBe(0);
  });

  test("small values in V/K get round ticks too", () => {
    const axis = axisFor([2e-5, 2.1e-4]);

    expect(axis?.dtick).toBeCloseTo(5e-5, 12);
    expect(axis?.range?.[0]).toBeCloseTo(0, 12);
    expect(axis?.range?.[1]).toBeCloseTo(2.5e-4, 12);
  });

  test("gaps and values that are not finite are ignored", () => {
    expect(axisFor([null, 10, Number.NaN, 100])?.range).toEqual([0, 120]);
  });

  test("with no values, Plotly chooses", () => {
    expect(axisFor([null])?.range).toBeUndefined();
    expect(axisFor([])?.dtick).toBeUndefined();
  });

  test("measurements and reference lines count, and hidden ones do not", () => {
    const { layout } = buildFigure(
      {
        ...INPUT,
        measurements: { label: "M", temperatureK: [100], values: [10] },
        referenceLines: [{ value: 90, label: "E" }],
      },
      THEME,
    );

    expect(layout.yaxis?.range).toEqual([0, 100]);
  });
});

describe("interpolated points", () => {
  const measurements = { label: "M", temperatureK: [100], values: [10] };
  const interpolated = { label: "I", temperatureK: [900], values: [80, null] };

  test("are a series of their own, below the measured points", () => {
    const { data } = buildFigure(
      { ...INPUT, measurements, interpolated },
      THEME,
    );

    expect(data.map(({ name }) => name)).toEqual(["I", "M"]);
    expect(data[0]).toMatchObject({
      mode: "markers",
      marker: { color: THEME.curves.orange },
    });
  });

  test("lie below the model lines, as do the measured points", () => {
    const { data } = buildFigure(
      {
        ...INPUT,
        curves: [{ id: "a", label: "A", temperatureK: [100], values: [10] }],
        measurements,
        interpolated,
      },
      THEME,
    );

    // Plotly draws later series on top.
    expect(data.map(({ name }) => name)).toEqual(["I", "M", "A"]);
  });

  test("count towards both axes", () => {
    const { layout } = buildFigure({ ...INPUT, interpolated }, THEME);

    expect(layout.xaxis?.range).toEqual([0, 900]);
    expect(layout.yaxis?.range?.[1]).toBeGreaterThanOrEqual(80);
  });

  test("with none, no series", () => {
    const { data } = buildFigure({ ...INPUT, measurements }, THEME);

    expect(data.map(({ name }) => name)).toEqual(["M"]);
  });
});

describe("the area outside the fit range", () => {
  test("is shaded on both sides, below the data", () => {
    expect(
      shapes({
        fitRange: { minK: 50, maxK: 600 },
        curves: [{ id: "a", label: "A", temperatureK: [800], values: [1] }],
      }),
    ).toMatchObject([
      { type: "rect", layer: "below", x0: 0, x1: 50, fillcolor: "outside" },
      { type: "rect", layer: "below", x0: 600, x1: 800 },
    ]);
  });

  test("is not drawn where there is none, or with no fit range", () => {
    expect(shapes({ fitRange: { minK: 0, maxK: 800 } })).toEqual([]);
    expect(shapes({})).toEqual([]);
  });
});

test("a reference line is dashed across the plot, with its label", () => {
  const { layout } = buildFigure(
    { ...INPUT, referenceLines: [{ value: 900, label: "E_g" }] },
    THEME,
  );

  expect(layout.shapes).toMatchObject([
    { type: "line", xref: "paper", y0: 900, y1: 900, line: { dash: "dash" } },
  ]);
  expect(layout.annotations).toMatchObject([{ y: 900, text: "E<sub>g</sub>" }]);
});

test("a reference line can put its label under it", () => {
  const { layout } = buildFigure(
    {
      ...INPUT,
      referenceLines: [
        { value: 2, label: "above" },
        { value: 1, label: "below", labelBelow: true },
      ],
    },
    THEME,
  );

  expect(layout.annotations).toMatchObject([
    { y: 2, yanchor: "bottom" },
    { y: 1, yanchor: "top" },
  ]);
});

test("a reference curve is drawn in the line's style, labelled at its last point", () => {
  const { data, layout } = buildFigure(
    {
      ...INPUT,
      referenceLines: [
        {
          value: 1.2,
          label: "limit",
          labelBelow: true,
          curve: { temperatureK: [300, 600], values: [1.34, 1.2] },
        },
      ],
    },
    THEME,
  );

  expect(layout.shapes).toEqual([]);
  expect(data).toMatchObject([
    {
      x: [300, 600],
      y: [1.34, 1.2],
      showlegend: false,
      hoverinfo: "skip",
      line: { color: THEME.axis, dash: "dash", width: 1 },
    },
  ]);
  expect(layout.annotations).toMatchObject([
    { xref: "x", x: 600, y: 1.2, yanchor: "top", text: "limit" },
  ]);
});

test("the figure does not share arrays with its input", () => {
  const temperatureK = [100];
  const { data } = buildFigure(
    {
      ...INPUT,
      curves: [{ id: "a", label: "A", temperatureK, values: [1] }],
    },
    THEME,
  );

  expect((data[0] as { x: number[] }).x).not.toBe(temperatureK);
});

describe("a wavevector axis", () => {
  const xaxis = (input: Partial<FigureInput>) =>
    buildFigure({ ...INPUT, ...input }, THEME).layout.xaxis;

  test("shows ticks at spacing appropriate to its signed span", () => {
    const wavevector = xaxis({ xAxisSpan: [-2, 2] });
    expect(wavevector).toMatchObject({
      range: [-2, 2],
      ticks: "outside",
    });
    expect(wavevector).not.toHaveProperty("dtick");
  });

  test("with no scale, keeps its title but shows no values or tick marks", () => {
    const bare = xaxis({
      xAxisSpan: [-2, 2],
      xAxisTitle: "k",
      xAxisScale: false,
    });
    expect(bare).toMatchObject({
      range: [-2, 2],
      title: { text: "k" },
      showticklabels: false,
      ticks: "",
      showline: true,
    });
  });

  test("leaves a temperature axis as it was", () => {
    expect(xaxis({})).toMatchObject({ range: [0, 800], dtick: 100 });
    expect(xaxis({})).not.toHaveProperty("showticklabels");
  });
});

test("isolated finite curve points remain visible without bridging null gaps", () => {
  const { data } = buildFigure(
    {
      ...INPUT,
      curves: [
        {
          id: "partial",
          label: "Partial",
          temperatureK: [100, 200, 300, 400, 500, 600],
          values: [1, null, 3, 4, null, 6],
        },
      ],
    },
    THEME,
  );
  expect(data[0]).toMatchObject({
    mode: "lines+markers",
    connectgaps: false,
    y: [1, null, 3, 4, null, 6],
    marker: { size: [6, 0, 0, 0, 0, 6] },
  });
});

test("a point between non-finite neighbours is marked too", () => {
  const { data } = buildFigure(
    {
      ...INPUT,
      curves: [
        {
          id: "partial",
          label: "Partial",
          temperatureK: [100, 200, 300],
          values: [Number.NaN, 5, Number.POSITIVE_INFINITY],
        },
      ],
    },
    THEME,
  );
  expect(data[0]).toMatchObject({ marker: { size: [0, 6, 0] } });
});

describe("the y axis's limit", () => {
  const curve = (values: number[]) => ({
    id: "model",
    label: "Model",
    temperatureK: values.map((_, at) => 100 * (at + 1)),
    values,
  });

  test("a curve far past the plausible span is cut at it, and the rest keep their scale", () => {
    const range = buildFigure(
      {
        ...INPUT,
        curves: [curve([-200, -150, -1e9])],
        yLimit: { min: -3000, max: 3000 },
      },
      THEME,
    ).layout.yaxis?.range as [number, number];
    expect(range[0]).toBeGreaterThanOrEqual(-3500);
    expect(range[1]).toBeLessThanOrEqual(500);
  });

  test("within the span, the axis follows the curves as before", () => {
    const limited = buildFigure(
      {
        ...INPUT,
        curves: [curve([-200, -150])],
        yLimit: { min: -3000, max: 3000 },
      },
      THEME,
    ).layout.yaxis?.range;
    const free = buildFigure({ ...INPUT, curves: [curve([-200, -150])] }, THEME)
      .layout.yaxis?.range;
    expect(limited).toEqual(free);
  });

  test("measured points past the span still set the axis, as they are data", () => {
    const range = buildFigure(
      {
        ...INPUT,
        curves: [curve([-200, -1e9])],
        measurements: {
          label: "M",
          temperatureK: [100, 200],
          values: [-200, 5000],
        },
        yLimit: { min: -3000, max: 3000 },
      },
      THEME,
    ).layout.yaxis?.range as [number, number];
    expect(range[1]).toBeGreaterThanOrEqual(5000);
    // The model's far value is still cut at the span, on a round tick below it.
    expect(range[0]).toBeGreaterThan(-10000);
  });
});

test("a log x axis spans its values in decades, and labels references there", () => {
  const { layout } = buildFigure(
    {
      ...INPUT,
      curves: [
        { id: "s", label: "S", temperatureK: [1e18, 1e20], values: [300, 100] },
      ],
      referenceLines: [
        {
          value: 100,
          label: "SPB",
          curve: { temperatureK: [1e19, 1e20], values: [200, 100] },
        },
      ],
      xAxisSpan: [1e17, 1e21],
      xAxisLog: true,
    },
    THEME,
  );
  expect(layout.xaxis?.type).toBe("log");
  expect(layout.xaxis?.range).toEqual([17, 21]);
  expect(layout.annotations?.[0]?.x).toBeCloseTo(20, 9);
});

test("a log y axis takes in the measured points too", () => {
  const [low] = buildFigure(
    {
      ...INPUT,
      curves: [{ id: "m", label: "μ", temperatureK: [100], values: [100] }],
      measurements: { label: "data", temperatureK: [200], values: [1] },
      yAxisLog: true,
    },
    THEME,
  ).layout.yaxis?.range as [number, number];
  expect(low).toBeLessThan(0);
});

test("a reference curve can take its label at its first point", () => {
  const { layout } = buildFigure(
    {
      ...INPUT,
      referenceLines: [
        {
          value: 200,
          label: "SPB",
          labelAtStart: true,
          curve: { temperatureK: [1e19, 1e20], values: [200, 100] },
        },
      ],
      xAxisLog: true,
    },
    THEME,
  );
  expect(layout.annotations?.[0]?.x).toBeCloseTo(19, 9);
  expect(layout.annotations?.[0]?.xanchor).toBe("left");
});

test("a reference label on a log y axis is placed in decades", () => {
  const { layout } = buildFigure(
    {
      ...INPUT,
      yAxisLog: true,
      referenceLines: [
        {
          value: 100,
          label: "Snyder",
          curve: { temperatureK: [100, 200], values: [1000, 100] },
        },
      ],
    },
    THEME,
  );
  expect(layout.annotations?.[0]?.y).toBeCloseTo(2, 9);
});

test("a reference curve named in the legend has no label on the chart", () => {
  const { data, layout } = buildFigure(
    {
      ...INPUT,
      referenceLines: [
        {
          value: 200,
          label: "SPB",
          inLegend: true,
          curve: { temperatureK: [100, 200], values: [200, 100] },
        },
      ],
    },
    THEME,
  );
  expect(layout.annotations ?? []).toHaveLength(0);
  const reference = data.find((trace) => trace.name === "SPB");
  expect(reference && "showlegend" in reference && reference.showlegend).toBe(
    true,
  );
});
