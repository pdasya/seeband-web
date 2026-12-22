import { useId } from "react";

import {
  bulkLaw,
  bulkLaws,
  compositionBands,
  FIT_MODEL_STRINGS,
  fitModeOf,
  grainBoundariesOffered,
  hasGrainBoundaries,
  KANE_PARABOLIC_MODEL,
  offersExplicitDpb,
  type Selection,
  settingsFor,
  THREE_BAND_MODEL,
  withGrainBoundaries,
} from "@entities/fit-model";
import { useSessionStore } from "@entities/session";
import type { Quantity, Schema } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { plainSubscripts } from "@shared/lib/subscripts";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@shared/ui/select";
import { Switch } from "@shared/ui/switch";

import { BandCards } from "./band-cards";
import { ChoiceGroup, Group } from "./choice-group";
import { ExplicitDpbControls } from "./explicit-dpb-controls";
import { FitRangeFields } from "./fit-range-fields";

const { model: text } = FIT_MODEL_STRINGS;
const { data: dataText } = SHARED_STRINGS;

type Model = Schema<"ModelResponse">;
type Mode = Schema<"FitModeResponse">;
type SetSelection = (selection: Partial<Selection>) => void;

const quantitySymbol = (quantity: Quantity): string =>
  dataText.quantities[quantity].symbol;

const modeLabel = (mode: Mode): string =>
  mode.quantities.map(quantitySymbol).join(" + ");

const compactModeLabel = (mode: Mode): string =>
  mode.quantities.map(quantitySymbol).join("+");

const disabledReason = (mode: Mode): string => {
  const issue = mode.known_issues.find(({ id }) =>
    mode.disabled_by.includes(id),
  );
  const known: Record<string, string> = text.disabledReasons;

  return (issue && known[issue.message_key]) ?? text.disabledReason;
};

const scatteringLabel = (id: string): string => {
  const known: Record<string, string> = text.scatteringNames;

  return known[id] ?? id;
};

/** Off and disabled where the bulk law has none (ionized impurities); on, it adds G_GB and E_b. */
const GrainBoundarySwitch = ({
  scattering,
  offered,
  onChange,
}: {
  scattering: string | null;
  offered: readonly string[];
  onChange: (scattering: string) => void;
}) => {
  const id = useId();
  const base = scattering === null ? null : bulkLaw(scattering, offered);
  const available = base !== null && grainBoundariesOffered(base, offered);

  return (
    <div className="mt-2 flex items-center gap-2">
      <Switch
        id={id}
        checked={available && hasGrainBoundaries(scattering, offered)}
        disabled={!available}
        onCheckedChange={(on) => {
          if (base !== null) {
            onChange(withGrainBoundaries(base, on, offered));
          }
        }}
      />
      <label
        htmlFor={id}
        className={`text-xs whitespace-nowrap${available ? "" : " text-muted-foreground"}`}
      >
        {text.grainBoundaries}
      </label>
    </div>
  );
};

/**
 * Kane + parabolic counts E_F and band 2 from band 1, whichever is Kane, and DPB and one band from
 * their own references, so values of one name would mean another state: it keeps its own.
 */
const carriedValues = ({
  id,
  selection,
  from,
  to,
}: {
  id: string;
  selection: Selection;
  from: Mode | undefined;
  to: Mode | undefined;
}) => {
  const carry =
    id !== KANE_PARABOLIC_MODEL && selection.model !== KANE_PARABOLIC_MODEL;

  return from === undefined || to === undefined || !carry
    ? undefined
    : { from, to };
};

/** Compositions are the model alone, so the DPB settings stay for a way back. */
const modelSelection = (
  next: Model,
  selection: Selection,
): Partial<Selection> | null => {
  if (next.id === THREE_BAND_MODEL || next.id === KANE_PARABOLIC_MODEL) {
    return { bands: compositionBands({ ...selection, model: next.id }) };
  }

  if (offersExplicitDpb(next)) {
    return {
      parameterization: selection.parameterization ?? "explicit_fermi_v1",
      bandConfiguration: selection.bandConfiguration ?? "vb_cb",
    };
  }

  return null;
};

const useSwitchTo = (models: readonly Model[], mode: Mode | undefined) => {
  const selection = useSessionStore((state) => state.selection);
  const saved = useSessionStore((state) => state.savedModelSettings);
  const setSelection = useSessionStore((state) => state.setSelection);
  const chooseModel = useSessionStore((state) => state.chooseModel);

  return (id: string, then: Partial<Selection> = {}) => {
    const next = models.find((candidate) => candidate.id === id);

    if (next === undefined || selection.model === id) {
      return;
    }
    const settings = settingsFor(next, saved[id]);
    const to = fitModeOf(next, settings.fitMode);
    chooseModel(id, settings, carriedValues({ id, selection, from: mode, to }));
    const bands = modelSelection(next, selection);

    if (bands !== null) {
      setSelection(bands);
    }

    if (Object.keys(then).length > 0) {
      setSelection(then);
    }
  };
};

const FitModeGroup = ({
  model,
  mode,
  selection,
}: {
  model: Model;
  mode: Mode | undefined;
  selection: Selection;
}) => {
  const setSelection = useSessionStore((state) => state.setSelection);
  const chooseFitMode = useSessionStore((state) => state.chooseFitMode);

  return (
    <ChoiceGroup
      label={text.fitMode}
      segmented
      value={mode?.id ?? null}
      onChange={(id) => {
        const next = settingsFor(model, {
          fitMode: id,
          scattering: selection.scattering,
          band1Degeneracy: selection.band1Degeneracy,
          band2Degeneracy: selection.band2Degeneracy,
        });
        const to = fitModeOf(model, next.fitMode);

        if (mode === undefined || to === undefined) {
          setSelection(next);
        } else {
          chooseFitMode(next, mode, to);
        }
      }}
      options={model.fit_modes.map((candidate) => ({
        id: candidate.id,
        label: compactModeLabel(candidate),
        ariaLabel: plainSubscripts(modeLabel(candidate)),
        disabled: candidate.disabled,
      }))}
    />
  );
};

const ScatteringGroup = ({
  mode,
  scattering,
  setSelection,
}: {
  mode: Mode;
  scattering: string | null;
  setSelection: SetSelection;
}) => (
  <Group label={text.scattering}>
    <Select
      value={scattering === null ? "" : bulkLaw(scattering, mode.scattering)}
      onValueChange={(base) => {
        const on = hasGrainBoundaries(scattering, mode.scattering);
        setSelection({
          scattering: withGrainBoundaries(base, on, mode.scattering),
        });
      }}
    >
      <SelectTrigger
        className="h-8 w-full text-[13px]"
        aria-label={text.scattering}
      >
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {bulkLaws(mode.scattering).map((id) => (
          <SelectItem key={id} value={id} className="text-[13px]">
            {scatteringLabel(id)}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
    {mode.scattering.some((id) => bulkLaw(id, mode.scattering) !== id) && (
      <GrainBoundarySwitch
        scattering={scattering}
        offered={mode.scattering}
        onChange={(next) => {
          setSelection({ scattering: next });
        }}
      />
    )}
  </Group>
);

const FitSettings = ({
  model,
  mode,
  selection,
  minK,
  maxK,
}: {
  model: Model;
  mode: Mode | undefined;
  selection: Selection;
  minK: number;
  maxK: number;
}) => {
  const setSelection = useSessionStore((state) => state.setSelection);

  return (
    <div className="flex flex-col gap-3 border-t pt-3">
      <FitModeGroup model={model} mode={mode} selection={selection} />
      {model.fit_modes
        .filter(({ disabled }) => disabled)
        .map((disabled) => (
          <span key={disabled.id} className="text-xs text-muted-foreground">
            {`${modeLabel(disabled)}: ${disabledReason(disabled)}`}
          </span>
        ))}

      {mode !== undefined && mode.scattering.length > 0 && (
        <ScatteringGroup
          mode={mode}
          scattering={selection.scattering}
          setSelection={setSelection}
        />
      )}

      <FitRangeFields
        minK={minK}
        maxK={maxK}
        onCommit={(minTemperatureK, maxTemperatureK) => {
          setSelection({ minTemperatureK, maxTemperatureK });
        }}
      />
    </div>
  );
};

export const ModelControls = ({ models }: { models: readonly Model[] }) => {
  const selection = useSessionStore((state) => state.selection);
  const model = models.find(({ id }) => id === selection.model);
  const mode = fitModeOf(model, selection.fitMode);
  const switchTo = useSwitchTo(models, mode);

  if (
    model === undefined ||
    selection.minTemperatureK === null ||
    selection.maxTemperatureK === null
  ) {
    return null;
  }

  return (
    <div className="mt-3 flex flex-col gap-2">
      <BandCards models={models} switchTo={switchTo} />
      {offersExplicitDpb(model) && <ExplicitDpbControls />}

      <FitSettings
        model={model}
        mode={mode}
        selection={selection}
        minK={selection.minTemperatureK}
        maxK={selection.maxTemperatureK}
      />
    </div>
  );
};
