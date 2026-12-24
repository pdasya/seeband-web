import { useState } from "react";

import { type SessionFile } from "@entities/session";
import { parseNumber } from "@shared/lib/numbers";

import { type HallMassConvention, legacyVector } from "../lib/legacy-dpb";
import { migrationInputs, migrationMass } from "../lib/legacy-mass";

const savedMultiplicities = (session: SessionFile) => ({
  n1:
    session.content.fit?.request?.band_1_degeneracy ??
    session.content.selection.band1Degeneracy,
  n2:
    session.content.fit?.request?.band_2_degeneracy ??
    session.content.selection.band2Degeneracy,
});

/** The saved Hall mass of a three-quantity fit, which the conversion then uses. */
const savedHallMass = (session: SessionFile): number | undefined => {
  const mode = session.content.selection.fitMode ?? "dpb_s_rho";
  const vector = legacyVector(session.content);
  const hallMass = mode === "dpb_s_rho_rh" ? vector?.m1 : undefined;

  return hallMass !== undefined && hallMass > 0 ? hallMass : undefined;
};

export const useMigrationForm = (session: SessionFile) => {
  const hallMass = savedHallMass(session);
  const saved = savedMultiplicities(session);
  const savedN1 = saved.n1;
  const [convention, setConvention] = useState<HallMassConvention | "">(
    savedN1 === 1 ? "single_valley" : "",
  );
  const [mass, setMass] = useState("");
  const [n1, setN1] = useState(String(saved.n1));
  const [n2, setN2] = useState(String(saved.n2));
  const massValue = migrationMass({
    hallMass,
    convention,
    savedN1,
    typed: parseNumber(mass),
  });

  return {
    hallMass,
    savedN1,
    convention,
    setConvention,
    mass,
    setMass,
    n1,
    setN1,
    n2,
    setN2,
    massValue,
    inputs: migrationInputs(massValue, parseNumber(n1), parseNumber(n2)),
  };
};
