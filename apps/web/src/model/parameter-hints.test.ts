import { describe, expect, it } from "vitest";

import { parameterHint } from "@model/parameter-hints";
import type { ParameterDescription } from "@model/parameters";

const LAWS = [
  "acPh",
  "dis",
  "acPhDis",
  "ionized",
  "acPhGB",
  "disGB",
  "acPhDisGB",
];

function described(name: string): ParameterDescription {
  return {
    name,
    meaning: "server meaning",
    display_unit: "eV",
  } as ParameterDescription;
}

const hint = (model: string, name: string, law: string | null) =>
  parameterHint(described(name), model, law ?? "acPh", LAWS);

// Every parameter the core serves on Model fit, by model and the laws it is served under
// (2026-12-18). Each has its own short text rather than the description's meaning.
const SERVED: Record<string, Record<string, string[]>> = {
  spb: {
    band_mass: LAWS,
    fermi_energy: LAWS,
    A: ["acPh", "acPhDis", "ionized", "acPhGB", "acPhDisGB"],
    F: ["dis", "disGB"],
    C: ["acPhDis", "acPhDisGB"],
    gb_ratio: ["acPhGB", "disGB", "acPhDisGB"],
    gb_barrier_k: ["acPhGB", "disGB", "acPhDisGB"],
  },
  dpb: {
    m1: LAWS,
    m_eff: ["acPh", "dis", "acPhDis", "ionized"],
    mass_ratio: LAWS,
    band_gap: ["acPh", "dis", "acPhDis", "ionized"],
    band_offset_k: LAWS,
    fermi_energy: LAWS,
    A: ["acPh", "acPhDis", "ionized", "acPhGB", "acPhDisGB"],
    B: ["acPh", "acPhDis", "ionized", "acPhGB", "acPhDisGB"],
    C: ["acPhDis", "acPhDisGB"],
    D: ["acPhDis", "acPhDisGB"],
    F: ["dis", "disGB"],
    G: ["dis", "disGB"],
    gb_ratio: ["acPhGB", "disGB", "acPhDisGB"],
    gb_barrier_k: ["acPhGB", "disGB", "acPhDisGB"],
  },
  tpb: {
    fermi_energy: LAWS,
    "b1.mass_me": LAWS,
    "b2.mass_ratio": LAWS,
    "b3.mass_ratio": LAWS,
    "b2.edge_offset_k": LAWS,
    "b3.edge_offset_k": LAWS,
    "b2.weight": LAWS,
    "b3.weight": LAWS,
    "b1.crossover_ratio": ["acPhDis", "acPhDisGB"],
    "b2.crossover_ratio": ["acPhDis", "acPhDisGB"],
    "b3.crossover_ratio": ["acPhDis", "acPhDisGB"],
    A: ["acPh", "acPhDis", "ionized", "acPhGB", "acPhDisGB"],
    F: ["dis", "disGB"],
    gb_ratio: ["acPhGB", "disGB", "acPhDisGB"],
    gb_barrier_k: ["acPhGB", "disGB", "acPhDisGB"],
  },
  skb: {
    band_mass: ["acPh"],
    fermi_energy: ["acPh"],
    kane_gap_ev: ["acPh"],
    A: ["acPh"],
  },
  kpb: {
    fermi_energy: ["acPh", "acPhGB"],
    "b1.mass_me": ["acPh", "acPhGB"],
    "b2.mass_ratio": ["acPh", "acPhGB"],
    "b2.edge_offset_k": ["acPh", "acPhGB"],
    "b2.weight": ["acPh", "acPhGB"],
    kane_gap_ev: ["acPh", "acPhGB"],
    A: ["acPh", "acPhGB"],
    gb_ratio: ["acPhGB"],
    gb_barrier_k: ["acPhGB"],
  },
};

describe("short parameter hints", () => {
  it("has its own short text for every served parameter and law", () => {
    for (const [model, names] of Object.entries(SERVED)) {
      for (const [name, laws] of Object.entries(names)) {
        for (const law of laws) {
          const text = hint(model, name, law);
          expect(text, `${model} ${name} ${law}`).not.toContain(
            "server meaning",
          );
          expect(text.length, `${model} ${name} ${law}`).toBeLessThan(160);
        }
      }
    }
  });

  it("names the transport coefficient for A by its law", () => {
    expect(hint("spb", "A", "acPh")).toBe(
      "Acoustic-phonon conductivity coefficient; also known as the transport coefficient σ_E0; in S/m",
    );
    expect(hint("dpb", "A", "ionized")).toContain("at 300 K");
    expect(hint("dpb", "F", "dis")).toContain("in S/(m·K)");
    expect(hint("dpb", "B", "ionized")).toContain("(m₂/m₁)²");
    expect(hint("tpb", "b3.weight", "ionized")).toContain("(m₃/m₁)²");
    expect(hint("tpb", "b2.weight", "dis")).toContain("disorder strength");
  });

  it("uses the bulk law under grain boundaries and marks the bulk part of σ", () => {
    expect(hint("dpb", "A", "acPhDisGB")).toBe(
      `${hint("dpb", "A", "acPhDis")}; bulk, without grain boundaries`,
    );
    expect(hint("dpb", "B", "acPhGB")).toBe(hint("dpb", "B", "acPh"));
  });

  it("takes a model's own text over the law's", () => {
    expect(hint("skb", "A", "acPh")).toContain("parabolic limit");
    expect(hint("kpb", "b2.weight", "acPh")).toContain("empirical");
    expect(hint("spb", "fermi_energy", "acPh")).toContain("band edge");
  });

  it("without a law, keeps the law-free texts and falls back for the rest", () => {
    const free = (name: string) =>
      parameterHint(described(name), "spb", null, []);
    expect(free("fermi_energy")).toContain("band edge");
    expect(free("A")).toBe("server meaning, in eV");
  });

  it("picks the text of the law, not of another one", () => {
    expect(hint("dpb", "A", "acPhDis")).toContain("without disorder");
    expect(hint("dpb", "G", "dis")).toContain("disorder strength");
    expect(hint("dpb", "B", "acPhDis")).toContain("deformation potential");
    expect(hint("tpb", "F", "dis")).toContain("per kelvin");
    expect(hint("spb", "band_mass", "acPh")).toContain("only with R_H");
  });

  it("falls back to the meaning and unit for a parameter it does not know", () => {
    expect(hint("dpb", "new_parameter", "acPh")).toBe("server meaning, in eV");
  });
});
