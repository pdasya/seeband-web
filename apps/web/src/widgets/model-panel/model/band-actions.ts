import {
  addBand,
  type BandEdit,
  type BandShape,
  type BandType,
  type CompositionBand,
  configurationOf,
  fitModeOf,
  flippedForType,
  KANE_PARABOLIC_MODEL,
  mirroredBounds,
  modelForBands,
  NEW_DPB,
  parameterValues,
  removeBand,
  type Selection,
} from "@entities/fit-model";
import { useSessionStore } from "@entities/session";
import { typedIn } from "@features/fit";
import type { Schema } from "@shared/api";

import { type BandLayout, selectionOf, usableEdit } from "../lib/band-layout";

type Models = readonly Schema<"ModelResponse">[];
export type SwitchTo = (id: string, then?: Partial<Selection>) => void;

/** What a band card's actions read and call. */
export interface BandContext {
  models: Models;
  layout: BandLayout;
  scattering: string | null;
  switchTo: SwitchTo;
  setSelection: (selection: Partial<Selection>) => void;
}

export interface PendingEdit {
  band: number;
  edit: BandEdit;
}

export const applyEdit = (
  { models, switchTo }: Pick<BandContext, "models" | "switchTo">,
  edit: BandEdit,
) => {
  const before = useSessionStore.getState();
  const typed =
    before.selection.fitMode === null
      ? new Set<string>()
      : typedIn(before, before.selection.fitMode);
  switchTo(edit.model, selectionOf(edit));
  const state = useSessionStore.getState();
  const fitMode = state.selection.fitMode;

  if (fitMode === null) {
    return;
  }
  // An added band's own values go, so that it starts from the model's defaults.
  const kept = Object.fromEntries(
    Object.entries(state.parameters[fitMode] ?? {}).filter(
      ([name]) => !edit.fresh.includes(name),
    ),
  );
  const values = { ...kept, ...edit.values };
  for (const name of typedIn(state, fitMode)) {
    if (!(name in edit.values)) {
      typed.add(name);
    }
  }
  // Values worked out from the old bands are no one's choice, unless the user typed that one.
  state.setParameters(
    fitMode,
    values,
    Object.keys(values).filter((name) => !typed.has(name)),
    models.find(({ id }) => id === state.selection.model)?.fit_modes ?? [],
  );
};

/** The fit mode the store selects now, with its values. */
const currentModeValues = (models: Models) => {
  const state = useSessionStore.getState();
  const current = models.find(({ id }) => id === state.selection.model);
  const mode = fitModeOf(current, state.selection.fitMode);

  return mode === undefined
    ? undefined
    : {
        state,
        mode,
        modes: current?.fit_modes ?? [],
        values: parameterValues(
          mode,
          state.parameters[mode.id],
          state.selection,
        ),
      };
};

/** Mass and E_F flip sign together and their custom bounds mirror, keeping the start inside. */
const applySingleType = (models: Models, type: BandType | null) => {
  if (type === null) {
    return;
  }
  const current = currentModeValues(models);

  if (current === undefined) {
    return;
  }
  const { state, mode, modes, values } = current;
  for (const [name, value] of Object.entries(flippedForType(values, type))) {
    state.setParameter(mode.id, name, value, modes);
    const bounds = state.customBounds[mode.id]?.[name];

    if (bounds !== undefined) {
      state.setCustomBounds(mode.id, name, mirroredBounds(bounds), modes);
    }
  }
};

/** E_F fills a CB above its lower edge, and a VB below its upper one. */
const fillsBand = (
  type: BandType,
  values: Readonly<Record<string, number>>,
) => {
  const fermi = values.fermi_energy;

  if (fermi === undefined || fermi === 0) {
    return true;
  }
  const offset = values["b2.edge_offset_k"] ?? 0;

  return type === "cb"
    ? fermi > Math.min(0, offset)
    : fermi < Math.max(0, offset);
};

/** With bands of one type, E_F and its bounds move inside band 1, or there are no carriers. */
const fillOneType = (models: Models, next: readonly CompositionBand[]) => {
  const [first, second] = next;

  if (
    first === undefined ||
    second === undefined ||
    first.type !== second.type
  ) {
    return;
  }
  const current = currentModeValues(models);

  if (current === undefined || fillsBand(first.type, current.values)) {
    return;
  }
  const { state, mode, modes, values } = current;
  state.setParameter(
    mode.id,
    "fermi_energy",
    -(values.fermi_energy ?? 0),
    modes,
  );
  const bounds = state.customBounds[mode.id]?.fermi_energy;

  if (bounds !== undefined) {
    state.setCustomBounds(
      mode.id,
      "fermi_energy",
      mirroredBounds(bounds),
      modes,
    );
  }
};

export const setBandType = (
  { models, layout, setSelection }: BandContext,
  index: number,
  type: BandType,
) => {
  const { count, kane, types, composition } = layout;

  if (count === 1) {
    applySingleType(models, type);
  } else if (count === 2 && !kane) {
    const first = types[0] ?? "vb";
    const second = types[1] ?? "cb";
    const configuration =
      index === 0
        ? configurationOf(type, second)
        : configurationOf(first, type);

    if (configuration !== null) {
      setSelection({
        bandConfiguration: configuration,
        // It belongs to the pair of bands it was set for.
        bandOffsetSlopeEvPerK: undefined,
      });
    }
  } else {
    const next = composition.map((band, at) =>
      at === index ? { ...band, type } : band,
    );
    setSelection({ bands: next });

    if (kane) {
      fillOneType(models, next);
    }
  }
};

export const setBandValleys = (
  { layout, setSelection }: BandContext,
  index: number,
  value: number,
) => {
  if (layout.count === 2 && !layout.kane) {
    setSelection(
      index === 0 ? { band1Degeneracy: value } : { band2Degeneracy: value },
    );
  } else {
    setSelection({
      bands: layout.composition.map((band, at) =>
        at === index ? { ...band, valleys: value } : band,
      ),
    });
  }
};

const addKeptBand = ({ layout, switchTo }: BandContext) => {
  const [first, second] = layout.types;
  const { valleys } = layout;

  if (layout.count === 1) {
    switchTo(
      "dpb",
      layout.explicitTypes
        ? {
            parameterization: NEW_DPB,
            bandConfiguration: first === "cb" ? "cb_cb" : "vb_cb",
          }
        : {},
    );
  } else if (layout.count === 2) {
    switchTo("tpb", {
      bands: [
        { type: first ?? "vb", valleys: valleys[0] ?? 1 },
        { type: second ?? "cb", valleys: valleys[1] ?? 1 },
        { type: second === "vb" ? "cb" : "vb", valleys: 1 },
      ],
    });
  }
};

export const addOneBand = (context: BandContext) => {
  const { layout, scattering } = context;
  const edit = usableEdit(
    layout,
    layout.editable === null
      ? null
      : addBand(layout.modelId, layout.editable, layout.values, scattering),
  );

  if (edit === null) {
    addKeptBand(context);
  } else {
    applyEdit(context, edit);
  }
};

const twoBands = (layout: BandLayout, kaneAt: number): CompositionBand[] =>
  layout.types.slice(0, 2).map((type, at) => ({
    type: type ?? (at === 0 ? "vb" : "cb"),
    valleys: layout.valleys[at] ?? 1,
    shape: at === kaneAt ? "kane" : "parabolic",
  }));

/** Two bands back to explicit DPB, which orders VB before CB. */
const toParabolicPair = ({ layout, switchTo }: BandContext) => {
  const [first, second] = layout.types;
  const { valleys } = layout;
  const inOrder = configurationOf(first ?? "vb", second ?? "cb");
  const [n1, n2] =
    inOrder === null ? [valleys[1], valleys[0]] : [valleys[0], valleys[1]];
  switchTo("dpb", {
    parameterization: NEW_DPB,
    bandConfiguration: inOrder ?? "vb_cb",
    band1Degeneracy: n1 ?? 1,
    band2Degeneracy: n2 ?? 1,
  });
};

export const setBandShape = (
  context: BandContext,
  index: number,
  shape: BandShape,
) => {
  const { layout, switchTo, setSelection, models } = context;
  const { count, kane } = layout;

  if (count === 1) {
    const kept = layout.types[0] ?? null;
    switchTo(modelForBands(1, shape));
    applySingleType(models, kept);
  } else if (shape === "kane" && !kane) {
    switchTo(KANE_PARABOLIC_MODEL, { bands: twoBands(layout, index) });
  } else if (shape === "kane") {
    // One Kane band at most: choosing another moves it.
    setSelection({ bands: twoBands(layout, index) });
  } else if (kane && layout.shapes[index] === "kane") {
    toParabolicPair(context);
  }
};

/** Removes band `index` at once, or returns the edit to confirm as it moves the reference. */
export const removeBandAt = (
  context: BandContext,
  index: number,
): PendingEdit | null => {
  const { layout, scattering, switchTo } = context;
  const edit = usableEdit(
    layout,
    layout.editable === null
      ? null
      : removeBand({
          model: layout.modelId,
          bands: layout.editable,
          values: layout.values,
          scattering,
          index,
        }),
  );

  if (edit === null) {
    switchTo(modelForBands(1, layout.shapes[0] ?? "parabolic"));

    return null;
  }

  if (edit.newReference === null) {
    applyEdit(context, edit);

    return null;
  }

  return { band: index + 1, edit };
};
