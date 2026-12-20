import { describe, expect, test } from "vitest";

import {
  checkedText,
  checkValue,
  formatDisplay,
  isUnusual,
  PLAUSIBLE,
  writtenNumber,
} from "@data/first-row-check";

describe("formatDisplay", () => {
  test("two decimals at most, with a comma and a real minus", () => {
    expect(formatDisplay(-245.834)).toBe("−245,83");
    expect(formatDisplay(300)).toBe("300");
    expect(formatDisplay(1.23456)).toBe("1,23");
    expect(formatDisplay(0.0123)).toBe("0,01");
    expect(formatDisplay(-8.983315395)).toBe("−8,98");
  });

  test("an exponent below 0,01 and from 10⁵", () => {
    expect(formatDisplay(-2.458e-4)).toBe("−2,46e−4");
    expect(formatDisplay(123456)).toBe("1,23e5");
    expect(formatDisplay(0)).toBe("0");
  });
});

describe("the first-row check", () => {
  test("converts SI to display units", () => {
    expect(checkValue("seebeck", -245.8e-6).value).toBeCloseTo(-245.8, 9);
    expect(checkValue("resistivity", 2e-5).value).toBeCloseTo(20, 9);
    expect(checkValue("hall", -3e-8).value).toBeCloseTo(-0.03, 12);
    expect(checkValue("conductivity", 5e4).value).toBe(5e4);
    expect(checkValue("temperature", 300).value).toBe(300);
  });

  test("an S file in V/K read as µV/K is unusual, the right unit is not", () => {
    // -245.8 µV/K written as -2.458e-4 with µV/K chosen: SI -2.458e-10 V/K.
    expect(checkValue("seebeck", -2.458e-10)).toMatchObject({ unusual: true });
    expect(checkValue("seebeck", -2.458e-4)).toMatchObject({ unusual: false });
  });

  test("each range's ends are plausible, and past them is not", () => {
    for (const [role, { min, max }] of Object.entries(PLAUSIBLE)) {
      const checked = role as keyof typeof PLAUSIBLE;
      expect(isUnusual(checked, max)).toBe(false);
      expect(isUnusual(checked, max * 1.01)).toBe(true);

      if (min > 0) {
        expect(isUnusual(checked, min)).toBe(false);
        expect(isUnusual(checked, min * 0.99)).toBe(true);
      }
    }
    // Negative S and R_H count by size; a temperature above 1500 K is unusual.
    expect(isUnusual("seebeck", -100)).toBe(false);
    expect(isUnusual("temperature", 1600)).toBe(true);
  });
});

describe("the first row's text", () => {
  test("shows the value as the file writes it in the unit chosen, then in familiar units", () => {
    expect(
      checkedText("S", "-2.458e-4", "V/K", checkValue("seebeck", -2.458e-4)),
    ).toBe("S −2,46e−4 V/K = −245,8 µV/K");
    expect(
      checkedText("S", "-2.458e-4", "µV/K", checkValue("seebeck", -2.458e-10)),
    ).toBe("S −2,46e−4 µV/K");
    expect(checkedText("T", "300", "K", checkValue("temperature", 300))).toBe(
      "T 300 K",
    );
    expect(
      checkedText("T", "26.85", "°C", checkValue("temperature", 300)),
    ).toBe("T 26,85 °C = 300 K");
  });

  test("rounds what the file writes to two decimals, keeping its exponent form", () => {
    // The desktop examples write 16 decimals.
    expect(writtenNumber("25.0000000000000000")).toBe("25");
    expect(writtenNumber("-8.983315395000000e-6")).toBe("−8,98e−6");
    expect(writtenNumber("5.250014682999999e-7")).toBe("5,25e−7");
    expect(writtenNumber("1.0e-3")).toBe("1e−3");
    // Two decimals would show nothing of it, so it takes an exponent.
    expect(writtenNumber("0.000008983")).toBe("8,98e−6");
    expect(writtenNumber("12,345")).toBe("12,35");
    expect(writtenNumber("n/a")).toBe("n/a");
  });
});
