import { ExplicitDpbControls } from "@/model/ExplicitDpbControls";
import {
  compositionBands,
  THREE_BAND_MODEL,
  type BandType,
} from "@/model/composition";
import {
  bandCount,
  configurationOf,
  configurationTypes,
  flippedForType,
  mirroredBounds,
  modelForBands,
  shapeOf,
  singleBandType,
  type BandShape,
} from "@/model/bandRows";
import { parameterValues } from "@/model/parameters";
import { AlertCircleIcon, PlusIcon } from "lucide-react";
import { useEffect, useId, useState } from "react";

import { useModels } from "@/api/queries";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { formatNumber, parseNumber } from "@/lib/numbers";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import {
  firstModel,
  modelLabel,
  offersExplicitDpb,
  fitModeOf,
  settingsFor,
  type FitModeDescription,
  type ModelDescription,
} from "@/model/selection";
import {
  useSessionStore,
  type Quantity,
  type Selection,
} from "@/session/store";
import { Panel } from "@/shell/layout";
import { STRINGS } from "@/strings";
import { plainSubscripts, Subscripted } from "@/lib/subscripts";

const { model: text, data: dataText, composition: compositionText } = STRINGS;

function quantitySymbol(quantity: Quantity): string {
  return dataText.quantities[quantity].symbol;
}

function modeLabel(mode: FitModeDescription): string {
  return mode.quantities.map(quantitySymbol).join(" + ");
}

function disabledReason(mode: FitModeDescription): string {
  const issue = mode.known_issues.find(({ id }) =>
    mode.disabled_by.includes(id),
  );
  const known: Record<string, string> = text.disabledReasons;
  return (issue && known[issue.message_key]) ?? text.disabledReason;
}

function scatteringLabel(id: string): string {
  const known: Record<string, string> = text.scatteringNames;
  return known[id] ?? id;
}

function positiveOrNull(text: string): number | null {
  const number = parseNumber(text);
  return number !== null && number > 0 ? number : null;
}

function Group({
  label,
  hideLabel = false,
  children,
}: {
  label: string;
  /** For a choice that its options explain, such as SPB and DPB. Its control keeps the name. */
  hideLabel?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      {!hideLabel && (
        <span className="text-[13px] font-medium">
          <Subscripted text={label} />
        </span>
      )}
      {children}
    </div>
  );
}

function ChoiceGroup({
  label,
  hideLabel = false,
  value,
  onChange,
  options,
}: {
  label: string;
  hideLabel?: boolean;
  value: string | null;
  onChange: (value: string) => void;
  options: readonly {
    id: string;
    label: string;
    disabled?: boolean;
    /** Shown on hover or focus, and read as the option's description. */
    hint?: string;
  }[];
}) {
  const hintId = useId();
  return (
    <Group label={label} hideLabel={hideLabel}>
      <ToggleGroup
        type="single"
        variant="outline"
        className="w-full"
        aria-label={plainSubscripts(label)}
        value={value ?? ""}
        onValueChange={(next) => {
          // Pressing the chosen one would otherwise leave nothing chosen.
          if (next !== "") {
            onChange(next);
          }
        }}
      >
        {options.map((option) => {
          const item = (
            <ToggleGroupItem
              key={option.id}
              value={option.id}
              disabled={option.disabled === true}
              aria-describedby={
                option.hint === undefined ? undefined : `${hintId}-${option.id}`
              }
              // A tooltip's trigger sets its own data-state, so being chosen shows from aria-checked.
              className="flex-auto aria-checked:bg-accent aria-checked:text-accent-foreground"
            >
              <Subscripted text={option.label} />
            </ToggleGroupItem>
          );
          return option.hint === undefined ? (
            item
          ) : (
            <Tooltip key={option.id}>
              <TooltipTrigger asChild>{item}</TooltipTrigger>
              <TooltipContent>
                <Subscripted text={option.hint} />
              </TooltipContent>
            </Tooltip>
          );
        })}
      </ToggleGroup>
      {options.map(
        (option) =>
          option.hint !== undefined && (
            <span key={option.id} id={`${hintId}-${option.id}`} hidden>
              {option.hint}
            </span>
          ),
      )}
    </Group>
  );
}

/**
 * A number being typed stays as text, and reaches the session on leaving the field or on Enter, so
 * the steps on the way to it do not count. An unchanged value does not, as that would clear a result.
 */
function DegeneracyField({
  label,
  value,
  invalid,
  errorId,
  onInvalidChange,
  onCommit,
  compact = false,
}: {
  label: string;
  value: number;
  invalid: boolean;
  errorId: string;
  onInvalidChange: (invalid: boolean) => void;
  onCommit: (value: number) => void;
  /** Beside its label, as in a band row. */
  compact?: boolean;
}) {
  const id = useId();
  const [draft, setDraft] = useState(formatNumber(value));
  const commit = () => {
    const parsed = positiveOrNull(draft);
    const number = parsed !== null && Number.isInteger(parsed) ? parsed : null;
    onInvalidChange(number === null);
    if (number !== null) {
      setDraft(formatNumber(number));
      if (number !== value) {
        onCommit(number);
      }
    }
  };
  return (
    <div
      className={
        compact ? "flex items-center gap-1.5" : "flex flex-col gap-1.5"
      }
    >
      <label
        htmlFor={id}
        className={
          compact ? "text-xs text-muted-foreground" : "text-[13px] font-medium"
        }
      >
        {label}
      </label>
      <Input
        id={id}
        className={compact ? "w-14 text-right" : undefined}
        inputMode="decimal"
        autoComplete="off"
        value={draft}
        aria-invalid={invalid}
        aria-describedby={invalid ? errorId : undefined}
        onChange={(event) => {
          setDraft(event.target.value);
          onInvalidChange(false);
        }}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === "Enter") {
            commit();
          }
        }}
      />
    </div>
  );
}

export function DegeneracyFields({
  band1,
  band2,
  onBand1Commit,
  onBand2Commit,
}: {
  band1: number;
  band2: number;
  onBand1Commit: (value: number) => void;
  onBand2Commit: (value: number) => void;
}) {
  const errorId = useId();
  const [band1Invalid, setBand1Invalid] = useState(false);
  const [band2Invalid, setBand2Invalid] = useState(false);
  return (
    <div className="flex flex-col gap-1.5">
      <div className="grid grid-cols-2 gap-3">
        <DegeneracyField
          label="N₁"
          value={band1}
          invalid={band1Invalid}
          errorId={errorId}
          onInvalidChange={setBand1Invalid}
          onCommit={onBand1Commit}
        />
        <DegeneracyField
          label="N₂"
          value={band2}
          invalid={band2Invalid}
          errorId={errorId}
          onInvalidChange={setBand2Invalid}
          onCommit={onBand2Commit}
        />
      </div>
      {band1Invalid || band2Invalid ? (
        <span id={errorId} role="alert" className="text-xs text-destructive">
          {text.degeneracyInvalid}
        </span>
      ) : (
        <span className="text-xs text-muted-foreground">
          {text.degeneracyHint}
        </span>
      )}
    </div>
  );
}

const SUBSCRIPT_DIGITS = ["₁", "₂", "₃"];

function FitRangeFields({
  minK,
  maxK,
  onCommit,
}: {
  minK: number;
  maxK: number;
  onCommit: (minK: number, maxK: number) => void;
}) {
  const errorId = useId();
  const [minDraft, setMinDraft] = useState(formatNumber(minK));
  const [maxDraft, setMaxDraft] = useState(formatNumber(maxK));
  const [invalid, setInvalid] = useState(false);
  // Both together, as the two bounds only mean something as a pair.
  const commit = () => {
    const low = positiveOrNull(minDraft);
    const high = positiveOrNull(maxDraft);
    const valid = low !== null && high !== null && low < high;
    setInvalid(!valid);
    if (valid && (low !== minK || high !== maxK)) {
      onCommit(low, high);
    }
  };
  const commitOnEnter = (event: React.KeyboardEvent) => {
    if (event.key === "Enter") {
      commit();
    }
  };
  return (
    <Group label={text.range}>
      <div className="grid grid-cols-2 gap-3">
        <Input
          inputMode="decimal"
          autoComplete="off"
          aria-describedby={invalid ? errorId : undefined}
          aria-label={text.rangeMin}
          aria-invalid={invalid}
          value={minDraft}
          onChange={(event) => {
            setMinDraft(event.target.value);
            setInvalid(false);
          }}
          onBlur={commit}
          onKeyDown={commitOnEnter}
        />
        <Input
          inputMode="decimal"
          autoComplete="off"
          aria-describedby={invalid ? errorId : undefined}
          aria-label={text.rangeMax}
          aria-invalid={invalid}
          value={maxDraft}
          onChange={(event) => {
            setMaxDraft(event.target.value);
            setInvalid(false);
          }}
          onBlur={commit}
          onKeyDown={commitOnEnter}
        />
      </div>
      {invalid && (
        <span id={errorId} role="alert" className="text-xs text-destructive">
          {text.rangeInvalid}
        </span>
      )}
    </Group>
  );
}

/**
 * The model choice in two steps: how many bands (SB, DB, TB), then the shape of the band where
 * there is a choice. Each pair is one model of the API: SB is SPB or SKB, DB is DPB, TB is TPB.
 * Kane with a parabolic band (#284) waits for a physicist's check of its weight.
 */
/**
 * One row per band: its type, its shape and, with more than one band, its valley count N. The rows
 * choose the model: one band is SPB or SKB, two explicit DPB and three TPB.
 */
function BandRows({
  models,
  switchTo,
}: {
  models: readonly ModelDescription[];
  switchTo: (id: string, then?: Partial<Selection>) => void;
}) {
  const selection = useSessionStore((state) => state.selection);
  const parameters = useSessionStore((state) => state.parameters);
  const setSelection = useSessionStore((state) => state.setSelection);
  const errorId = useId();
  const [invalid, setInvalid] = useState<readonly boolean[]>([
    false,
    false,
    false,
  ]);
  const available = new Set(models.map(({ id }) => id));
  const dpb = models.find(({ id }) => id === "dpb");
  // Two bands get their types from the rows only where the API offers explicit DPB, and not in an
  // archived or legacy session, which keeps its own.
  const explicitTypes =
    dpb !== undefined &&
    offersExplicitDpb(dpb) &&
    (selection.parameterization ?? "explicit_fermi_v1") === "explicit_fermi_v1";
  const modelId = selection.model ?? "spb";
  const count = bandCount(modelId);
  const model = models.find(({ id }) => id === modelId);
  const mode = fitModeOf(model, selection.fitMode);
  const values =
    mode === undefined
      ? {}
      : parameterValues(mode, parameters[mode.id], selection);
  // Explicit band types exist only for Fermi-energy DPB; archived and legacy DPB keep theirs.
  const fixedTypes =
    count === 2 && selection.parameterization !== "explicit_fermi_v1";
  const composition = compositionBands(selection);
  const types: readonly (BandType | null)[] =
    count === 1
      ? [singleBandType(values.band_mass)]
      : count === 2
        ? fixedTypes && selection.parameterization === undefined
          ? [null, null]
          : configurationTypes(selection.bandConfiguration ?? "vb_cb")
        : composition.map(({ type }) => type);
  const valleys =
    count === 2
      ? [selection.band1Degeneracy, selection.band2Degeneracy]
      : composition.map((band) => band.valleys);

  /**
   * Sets the single band's type: the mass and E_F change sign together, and custom bounds of
   * either are mirrored with them, so the start stays inside its bounds.
   */
  const applySingleType = (type: BandType | null) => {
    const state = useSessionStore.getState();
    const current = models.find(({ id }) => id === state.selection.model);
    const currentMode = fitModeOf(current, state.selection.fitMode);
    if (type === null || currentMode === undefined) return;
    const currentValues = parameterValues(
      currentMode,
      state.parameters[currentMode.id],
      state.selection,
    );
    for (const [name, value] of Object.entries(
      flippedForType(currentValues, type),
    )) {
      state.setParameter(currentMode.id, name, value);
      const bounds = state.customBounds[currentMode.id]?.[name];
      if (bounds !== undefined)
        state.setCustomBounds(currentMode.id, name, mirroredBounds(bounds));
    }
  };

  const setType = (index: number, type: BandType) => {
    if (count === 1) {
      applySingleType(type);
    } else if (count === 2) {
      const first = types[0] ?? "vb";
      const second = types[1] ?? "cb";
      const configuration =
        index === 0
          ? configurationOf(type, second)
          : configurationOf(first, type);
      if (configuration !== null)
        setSelection({ bandConfiguration: configuration });
    } else {
      setSelection({
        bands: composition.map((band, at) =>
          at === index ? { ...band, type } : band,
        ),
      });
    }
  };

  const setValleys = (index: number, value: number) => {
    if (count === 2)
      setSelection(
        index === 0 ? { band1Degeneracy: value } : { band2Degeneracy: value },
      );
    else
      setSelection({
        bands: composition.map((band, at) =>
          at === index ? { ...band, valleys: value } : band,
        ),
      });
  };

  const addBand = () => {
    const [first, second] = types;
    if (count === 1) {
      // Archived and legacy DPB sessions keep their own bands.
      switchTo(
        "dpb",
        explicitTypes
          ? {
              parameterization: "explicit_fermi_v1",
              bandConfiguration: first === "cb" ? "cb_cb" : "vb_cb",
            }
          : {},
      );
    } else if (count === 2) {
      switchTo("tpb", {
        bands: [
          { type: first ?? "vb", valleys: selection.band1Degeneracy },
          { type: second ?? "cb", valleys: selection.band2Degeneracy },
          { type: "vb", valleys: 1 },
        ],
      });
    }
  };

  const removeBand = () => {
    const [first, second] = types;
    if (count === 3) {
      // Band 1 keeps its type; a CB band 1 needs a CB band 2 in explicit DPB.
      const configuration =
        configurationOf(first ?? "vb", second ?? "cb") ??
        (first === "cb" ? "cb_cb" : "vb_cb");
      switchTo("dpb", {
        ...(explicitTypes
          ? {
              parameterization: "explicit_fermi_v1" as const,
              bandConfiguration: configuration,
            }
          : {}),
        band1Degeneracy: composition[0]?.valleys ?? 1,
        band2Degeneracy: composition[1]?.valleys ?? 1,
      });
    } else if (count === 2) {
      // One band comes back as it was left, as each model keeps its own values.
      switchTo("spb");
    }
  };

  return (
    <Group label={text.bandRows} hideLabel>
      <div className="flex flex-col gap-2">
        {types.map((type, index) => (
          <div key={index} className="flex flex-col gap-1">
            <div className="flex min-h-8 items-center justify-between gap-2">
              <span className="text-[13px] font-medium whitespace-nowrap">
                {compositionText.band(index + 1)}
              </span>
              {count > 1 && (
                <DegeneracyField
                  // A new set of bands starts its field from its own value.
                  key={`${modelId}-${String(valleys[index])}`}
                  label={`N${SUBSCRIPT_DIGITS[index] ?? String(index + 1)}`}
                  value={valleys[index] ?? 1}
                  invalid={invalid[index] === true}
                  errorId={errorId}
                  compact
                  onInvalidChange={(next) => {
                    setInvalid((current) =>
                      current.map((value, at) => (at === index ? next : value)),
                    );
                  }}
                  onCommit={(value) => {
                    setValleys(index, value);
                  }}
                />
              )}
            </div>
            <div className="grid grid-cols-[2fr_3fr] gap-2">
              <ChoiceGroup
                label={text.bandType(index + 1)}
                hideLabel
                value={type}
                onChange={(next) => {
                  setType(index, next as BandType);
                }}
                options={(["vb", "cb"] as const).map((option) => ({
                  id: option,
                  label: compositionText.types[option],
                  disabled:
                    fixedTypes ||
                    (count === 2 &&
                      configurationOf(
                        index === 0 ? option : (types[0] ?? "vb"),
                        index === 1 ? option : (types[1] ?? "cb"),
                      ) === null),
                }))}
              />
              {count >= 3 ? (
                // Three bands are parabolic only, so the shape is stated, not chosen.
                <span className="flex h-9 items-center px-3 text-sm text-muted-foreground">
                  {text.shapes.parabolic}
                </span>
              ) : (
                <ChoiceGroup
                  label={text.bandShape(index + 1)}
                  hideLabel
                  value={shapeOf(modelId)}
                  onChange={(shape) => {
                    const kept = types[0] ?? null;
                    switchTo(modelForBands(1, shape as BandShape));
                    applySingleType(kept);
                  }}
                  options={(["parabolic", "kane"] as const).map((shape) => ({
                    id: shape,
                    label: text.shapes[shape],
                    ...(shape === "kane" && count > 1
                      ? { hint: text.kaneSingleOnly }
                      : {}),
                    // Kane is one band alone until Kane + parabolic (#284).
                    disabled:
                      (shape === "kane" && count > 1) ||
                      !available.has(modelForBands(1, shape)),
                  }))}
                />
              )}
            </div>
          </div>
        ))}
        <div className="flex items-center justify-between">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={
              count >= 3 ||
              !available.has(modelForBands(count + 1, "parabolic"))
            }
            onClick={addBand}
          >
            <PlusIcon aria-hidden="true" />
            {text.addBand}
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={count <= 1}
            onClick={removeBand}
          >
            {text.removeBand}
          </Button>
        </div>
        {invalid.some(Boolean) && (
          <span id={errorId} role="alert" className="text-xs text-destructive">
            {count === 2
              ? text.degeneracyInvalid
              : compositionText.valleysInvalid}
          </span>
        )}
      </div>
    </Group>
  );
}

function ModelControls({ models }: { models: readonly ModelDescription[] }) {
  const selection = useSessionStore((state) => state.selection);
  const saved = useSessionStore((state) => state.savedModelSettings);
  const setSelection = useSessionStore((state) => state.setSelection);
  const chooseFitMode = useSessionStore((state) => state.chooseFitMode);
  const chooseModel = useSessionStore((state) => state.chooseModel);

  const model = models.find(({ id }) => id === selection.model);
  const mode = fitModeOf(model, selection.fitMode);
  if (
    model === undefined ||
    selection.minTemperatureK === null ||
    selection.maxTemperatureK === null
  ) {
    return null;
  }
  const disabledModes = model.fit_modes.filter(({ disabled }) => disabled);

  function switchTo(id: string, then: Partial<Selection> = {}) {
    const next = models.find((candidate) => candidate.id === id);
    if (next === undefined || selection.model === id) return;
    const settings = settingsFor(next, saved[id]);
    const to = fitModeOf(next, settings.fitMode);
    chooseModel(
      id,
      settings,
      mode === undefined || to === undefined ? undefined : { from: mode, to },
    );
    // Three bands are the model alone, so the DPB settings stay for a way back.
    if (next.id === THREE_BAND_MODEL)
      setSelection({ bands: compositionBands(selection) });
    else if (offersExplicitDpb(next))
      setSelection({
        parameterization: selection.parameterization ?? "explicit_fermi_v1",
        bandConfiguration: selection.bandConfiguration ?? "vb_cb",
      });
    if (Object.keys(then).length > 0) setSelection(then);
  }

  return (
    <div className="mt-3 flex flex-col gap-4">
      <BandRows models={models} switchTo={switchTo} />
      {offersExplicitDpb(model) && <ExplicitDpbControls />}

      <div className="flex flex-col gap-1.5">
        <ChoiceGroup
          label={text.fitMode}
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
            label: modeLabel(candidate),
            disabled: candidate.disabled,
          }))}
        />
        {disabledModes.map((disabled) => (
          <span key={disabled.id} className="text-xs text-muted-foreground">
            {`${modeLabel(disabled)}: ${disabledReason(disabled)}`}
          </span>
        ))}
      </div>

      {mode !== undefined && mode.scattering.length > 0 && (
        <Group label={text.scattering}>
          <Select
            value={selection.scattering ?? ""}
            onValueChange={(scattering) => {
              setSelection({ scattering });
            }}
          >
            <SelectTrigger className="w-full" aria-label={text.scattering}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {mode.scattering.map((id) => (
                <SelectItem key={id} value={id}>
                  {scatteringLabel(id)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Group>
      )}

      <FitRangeFields
        minK={selection.minTemperatureK}
        maxK={selection.maxTemperatureK}
        onCommit={(minTemperatureK, maxTemperatureK) => {
          setSelection({ minTemperatureK, maxTemperatureK });
        }}
      />
    </div>
  );
}

/** Which fit can run: all of it comes from the model descriptions of the API. */
export function ModelPanel() {
  const { data, isPending, isError } = useModels();
  const models = data?.models;
  const selected = useSessionStore((state) => state.selection.model);
  const setSelection = useSessionStore((state) => state.setSelection);

  useEffect(() => {
    const model = models === undefined ? undefined : firstModel(models);
    if (selected === null && model !== undefined) {
      setSelection({
        model: model.id,
        ...(offersExplicitDpb(model)
          ? {
              parameterization: "explicit_fermi_v1" as const,
              bandConfiguration: "vb_cb" as const,
            }
          : {}),
        ...settingsFor(model),
        minTemperatureK: model.default_min_temperature_k,
        maxTemperatureK: model.default_max_temperature_k,
      });
    }
  }, [models, selected, setSelection]);

  return (
    <Panel
      title={text.title}
      action={
        selected !== null && (
          <span className="text-[13px] font-semibold text-muted-foreground">
            {modelLabel(selected)}
          </span>
        )
      }
    >
      {isPending && (
        <p role="status" className="mt-3 mb-0 text-xs text-muted-foreground">
          {text.loading}
        </p>
      )}
      {isError && (
        <div className="mt-3">
          <Alert variant="destructive">
            <AlertCircleIcon aria-hidden="true" />
            <AlertDescription>{text.loadFailed}</AlertDescription>
          </Alert>
        </div>
      )}
      {models !== undefined && <ModelControls models={models} />}
    </Panel>
  );
}
