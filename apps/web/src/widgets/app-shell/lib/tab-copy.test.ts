import { describe, expect, it } from "vitest";

import type { SessionFile } from "@entities/session";

import { packFile, unpackFile } from "./tab-copy";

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
