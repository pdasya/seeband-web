import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";

import type * as FitModel from "@entities/fit-model";
import type * as Session from "@entities/session";

import { download, useExport } from "./use-export";

vi.mock("@entities/session", async (importOriginal) => ({
  ...(await importOriginal<typeof Session>()),
  useModels: () => ({ data: undefined }),
  zipEntries: () => ({ "a.txt": "a" }),
  parametersFile: () => "",
  recordedHolds: () => ({}),
}));

vi.mock("./export-contents", () => ({
  exportContents: () =>
    Promise.resolve({
      header: [],
      mode: { id: "mode" },
      state: { selection: {}, parameters: {}, fit: {} },
      preFit: null,
      fit: null,
      graphs: [],
      missing: [],
      drawn: [],
      notDrawn: [],
    }),
}));

vi.mock("./export-requests", () => ({ sessionText: () => Promise.reject() }));

vi.mock("@entities/fit-model", async (importOriginal) => ({
  ...(await importOriginal<typeof FitModel>()),
  defaultHeld: () => [],
}));

vi.mock("fflate", () => {
  throw new TypeError("Failed to fetch dynamically imported module");
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("download", () => {
  test("clicks a link in the page, takes it away, and frees the file later", () => {
    vi.useFakeTimers();
    const create = vi
      .spyOn(URL, "createObjectURL")
      .mockReturnValue("blob:file");
    const revoke = vi.spyOn(URL, "revokeObjectURL").mockReturnValue();
    const clicked: { inPage: boolean; name: string; href: string }[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      clicked.push({
        inPage: document.body.contains(this),
        name: this.download,
        href: this.href,
      });
    });

    download("a.txt", "text");

    expect(create).toHaveBeenCalledTimes(1);
    expect(clicked).toEqual([
      { inPage: true, name: "a.txt", href: "blob:file" },
    ]);
    expect(document.querySelectorAll("a")).toHaveLength(0);
    expect(revoke).not.toHaveBeenCalled();
    vi.runAllTimers();
    expect(revoke).toHaveBeenCalledWith("blob:file");
  });
});

describe("useExport", () => {
  test("a ZIP whose packer cannot load fails as an export, and frees the buttons", async () => {
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:file");
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);
    const { result } = renderHook(() => useExport());

    await act(() => result.current.zip());

    expect(result.current.failed).toBe(true);
    expect(result.current.busy).toBe(false);
    expect(click).not.toHaveBeenCalled();
  });
});
