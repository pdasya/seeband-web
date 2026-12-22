import { describe, expect, it } from "vitest";

import {
  createSessionStore,
  type SessionFile,
  uncheckedSessionFile,
} from "@entities/session";

import { type PackedFile, packFile, unpackFile } from "./tab-copy";

type Data = SessionFile["content"]["data"];
type Run = NonNullable<SessionFile["content"]["runs"]>[number];

const dataOf = (text: string): Data =>
  ({ seebeck: { text } }) as unknown as Data;

const fileWith = (data: Data, runData: readonly Data[]): SessionFile =>
  ({
    format: "seeband-session",
    version: 4,
    content: {
      data,
      runs: runData.map((each, index) => ({
        number: index + 1,
        data: each,
      })) as unknown as Run[],
    },
  }) as unknown as SessionFile;

describe("the tab's copy", () => {
  it("writes each set of data once, and reads the same file back", () => {
    const loaded = dataOf("loaded");
    const earlier = dataOf("earlier");
    const file = fileWith(loaded, [loaded, earlier, earlier, loaded]);

    const packed = packFile(file);

    expect(packed.dataSets).toEqual([loaded, earlier]);
    expect(JSON.stringify(packed).split('"loaded"')).toHaveLength(2);
    expect(unpackFile(JSON.parse(JSON.stringify(packed)))).toEqual(file);
  });

  it("leaves a file with no runs as it is", () => {
    const file = fileWith(dataOf("loaded"), []);

    expect(packFile(file)).toEqual({ file, dataSets: [] });
  });

  it("refuses a copy whose reference names no set", () => {
    const packed = packFile(fileWith(dataOf("a"), [dataOf("b")]));

    expect(unpackFile({ ...packed, dataSets: [dataOf("a")] })).toBeNull();
  });
});

describe("a real session's copy", () => {
  const measurement = (text: string): SessionFile["content"]["data"] =>
    ({
      seebeck: {
        measurement: {
          temperature_k: [100, 200],
          values: [1e-4, 2e-4],
          points: 2,
          min_temperature_k: 100,
          max_temperature_k: 200,
          loaded_as: "seebeck",
        },
        source: { kind: "file", name: `${text}.txt` },
        extrapolated: false,
        text,
      },
    }) as SessionFile["content"]["data"];

  it("holds the loaded data, the other source's and the runs' once each, and reads back as the file", async () => {
    const loaded = measurement("loaded");
    const other = measurement("other");
    const store = createSessionStore();
    const run = store.getState().runs;
    expect(run).toEqual([]);
    store.setState({
      data: loaded,
      otherSource: { data: other, singleFile: null },
    });
    const state = store.getState();
    const runOf = (number: number, data: typeof loaded) =>
      ({
        number,
        finishedAt: "2026-12-22T10:00:00.000Z",
        selection: state.selection,
        parameters: {},
        start: null,
        customBounds: {},
        held: [],
        data,
        interpolation: state.interpolation,
        result: { status: "converged" },
      }) as unknown as NonNullable<SessionFile["content"]["runs"]>[number];
    store.setState({
      runs: [runOf(1, loaded), runOf(2, other), runOf(3, loaded)],
    });
    const file = uncheckedSessionFile(
      store.getState(),
      { appVersion: "1", apiVersion: null, saved: "2026-12-22T10:00:00.000Z" },
      () => null,
    );

    const text = JSON.stringify(packFile(file));

    expect(text.split('"text":"loaded"')).toHaveLength(2);
    expect(text.split('"text":"other"')).toHaveLength(2);
    const back = unpackFile(JSON.parse(text) as PackedFile);
    expect(back).toEqual(JSON.parse(JSON.stringify(file)));
  });
});
