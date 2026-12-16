import { typedIn } from "@/model/guessRun";
import { ExplicitDpbControls } from "@/model/ExplicitDpbControls";
import {
  compositionBands,
  KANE_PARABOLIC_MODEL,
  MAX_VALLEYS,
  THREE_BAND_MODEL,
  type BandType,
  type CompositionBand,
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
import {
  addBand,
  MAX_BANDS,
  removeBand,
  type Band,
  type BandEdit,
} from "@/model/bandEdit";
import { bandColor, colorVar } from "@/model/bandColors";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { AlertCircleIcon, MinusIcon, PlusIcon, Trash2Icon } from "lucide-react";
import { useEffect, useId, useState } from "react";

import { useModels } from "@/api/queries";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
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
  bulkLaw,
  bulkLaws,
  grainBoundariesOffered,
  hasGrainBoundaries,
  withGrainBoundaries,
} from "@/model/grainBoundary";
import {
  firstModel,
  modelLabel,
  modelName,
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

/** The same, without spaces, where a segment is narrow; its name keeps them. */
function compactModeLabel(mode: FitModeDescription): string {
  return mode.quantities.map(quantitySymbol).join("+");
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

/**
 * Grain boundaries on top of the chosen bulk law: off and disabled where the law has none, such
 * as ionized impurities. Turning them on adds G_GB and E_b to the parameters.
 */
function GrainBoundarySwitch({
  scattering,
  offered,
  onChange,
}: {
  scattering: string | null;
  offered: readonly string[];
  onChange: (scattering: string) => void;
}) {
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
          if (base !== null) onChange(withGrainBoundaries(base, on, offered));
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
  compact = false,
  segmented = false,
  value,
  onChange,
  options,
}: {
  label: string;
  hideLabel?: boolean;
  /** Smaller items, for a band row. */
  compact?: boolean;
  /** Segments on a muted track, the chosen one raised: the band cards' and fit settings' style. */
  segmented?: boolean;
  value: string | null;
  onChange: (value: string) => void;
  options: readonly {
    id: string;
    label: string;
    disabled?: boolean;
    /** Shown on hover or focus, and read as the option's description. */
    hint?: string;
    /** The option's name where its label is abbreviated. */
    ariaLabel?: string;
  }[];
}) {
  const hintId = useId();
  return (
    <Group label={label} hideLabel={hideLabel}>
      <ToggleGroup
        type="single"
        variant={segmented ? "default" : "outline"}
        className={
          segmented ? "w-full gap-0.5 rounded-md bg-muted p-0.5" : "w-full"
        }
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
              {...(option.ariaLabel === undefined
                ? {}
                : { "aria-label": option.ariaLabel })}
              disabled={option.disabled === true}
              aria-describedby={
                option.hint === undefined ? undefined : `${hintId}-${option.id}`
              }
              // A tooltip's trigger sets its own data-state, so being chosen shows from aria-checked.
              className={
                segmented
                  ? // zinc-600 on the muted track keeps 4.5:1; the chosen segment is white.
                    "h-7 min-w-0 flex-1 px-1.5 text-[13px] font-medium text-zinc-600 hover:bg-transparent hover:text-foreground aria-checked:bg-background aria-checked:text-foreground aria-checked:shadow-sm data-[state=on]:bg-background data-[state=on]:text-foreground data-[state=on]:shadow-sm data-[spacing=0]:rounded-sm data-[spacing=0]:first:rounded-sm data-[spacing=0]:last:rounded-sm"
                  : `flex-auto aria-checked:bg-accent aria-checked:text-accent-foreground${compact ? " h-8 px-1.5 text-[13px]" : ""}`
              }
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
      className={compact ? "flex items-center gap-1" : "flex flex-col gap-1.5"}
    >
      <label
        htmlFor={id}
        className={
          compact ? "w-5 text-[13px] font-medium" : "text-[13px] font-medium"
        }
      >
        {label}
      </label>
      <Input
        id={id}
        className={compact ? "h-8 w-9 px-1 text-center" : undefined}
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
          className="h-8 px-2 text-[13px]"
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
          className="h-8 px-2 text-[13px]"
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
 * One row per band: its type, its shape and, with more than one band, its valley count N. The rows
 * choose the model: one band is SPB or SKB, two explicit DPB or Kane + parabolic (one Kane band,
 * #284), and three TPB, which is parabolic only.
 */
/** A control that explains on hover or focus why it does nothing, as a disabled one takes neither. */
function Explained({
  reason,
  children,
}: {
  reason: string | null;
  children: React.ReactElement;
}) {
  if (reason === null) return children;
  return (
    <Tooltip>
      <TooltipTrigger asChild>{children}</TooltipTrigger>
      <TooltipContent>{reason}</TooltipContent>
    </Tooltip>
  );
}

/**
 * N of a band: − and + step it, and its field takes a typed count, which reaches the session on
 * leaving the field or on Enter. The three are joined, 24 px high.
 */
function ValleyStepper({
  band,
  value,
  invalid,
  errorId,
  onInvalidChange,
  onCommit,
}: {
  band: number;
  value: number;
  invalid: boolean;
  errorId: string;
  onInvalidChange: (invalid: boolean) => void;
  onCommit: (value: number) => void;
}) {
  const card = text.bandCard;
  const [draft, setDraft] = useState(formatNumber(value));
  const [shown, setShown] = useState(value);
  // A value set elsewhere, as by a step, starts the field again.
  if (shown !== value) {
    setShown(value);
    setDraft(formatNumber(value));
  }
  const step = (by: number) => {
    const next = Math.min(MAX_VALLEYS, Math.max(1, value + by));
    onInvalidChange(false);
    if (next !== value) onCommit(next);
  };
  const commit = () => {
    const parsed = positiveOrNull(draft);
    const number =
      parsed !== null && Number.isInteger(parsed) && parsed <= MAX_VALLEYS
        ? parsed
        : null;
    onInvalidChange(number === null);
    if (number !== null) {
      setDraft(formatNumber(number));
      if (number !== value) onCommit(number);
    }
  };
  const button =
    "inline-flex size-7 shrink-0 items-center justify-center border border-input bg-background text-foreground outline-none hover:bg-accent focus-visible:z-10 focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-50 [&_svg]:size-3.5";
  return (
    <div className="flex shrink-0 items-center">
      <button
        type="button"
        className={`${button} rounded-l-md`}
        aria-label={card.decrease(band)}
        disabled={value <= 1}
        onClick={() => {
          step(-1);
        }}
      >
        <MinusIcon aria-hidden="true" />
      </button>
      <input
        className="h-7 w-8 border-y border-input bg-background text-center font-mono text-[13px] outline-none focus-visible:z-10 focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive"
        inputMode="numeric"
        autoComplete="off"
        aria-label={`N${SUBSCRIPT_DIGITS[band - 1] ?? String(band)}`}
        aria-invalid={invalid}
        aria-describedby={invalid ? errorId : undefined}
        value={draft}
        onChange={(event) => {
          setDraft(event.target.value);
          onInvalidChange(false);
        }}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === "Enter") commit();
        }}
      />
      <button
        type="button"
        className={`${button} rounded-r-md`}
        aria-label={card.increase(band)}
        disabled={value >= MAX_VALLEYS}
        onClick={() => {
          step(1);
        }}
      >
        <PlusIcon aria-hidden="true" />
      </button>
    </div>
  );
}

/** The selection a set of bands needs beside its model, as `switchTo` takes it. */
function selectionOf(edit: BandEdit): Partial<Selection> {
  const [first, second] = edit.bands;
  if (edit.model === "dpb")
    return {
      parameterization: "explicit_fermi_v1",
      bandConfiguration:
        configurationOf(first?.type ?? "vb", second?.type ?? "cb") ?? "vb_cb",
      band1Degeneracy: first?.valleys ?? 1,
      band2Degeneracy: second?.valleys ?? 1,
    };
  if (edit.model === THREE_BAND_MODEL || edit.model === KANE_PARABOLIC_MODEL)
    return {
      bands: edit.bands.map(({ type, valleys, shape }) => ({
        type,
        valleys,
        shape,
      })),
    };
  return {};
}

function BandCards({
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
  const card = text.bandCard;
  const [invalid, setInvalid] = useState<readonly boolean[]>([
    false,
    false,
    false,
  ]);
  // A flag belongs to the band it was typed for, so other bands start without one.
  const bandsKey = `${selection.model ?? ""}:${String(selection.bands?.length ?? 0)}`;
  const [flagsFor, setFlagsFor] = useState(bandsKey);
  if (flagsFor !== bandsKey) {
    setFlagsFor(bandsKey);
    setInvalid([false, false, false]);
  }
  // A removal that makes another band the reference waits for a yes.
  const [pending, setPending] = useState<{
    band: number;
    edit: BandEdit;
  } | null>(null);
  const available = new Set(models.map(({ id }) => id));
  const dpb = models.find(({ id }) => id === "dpb");
  // Two bands get their types from the cards only where the API offers explicit DPB, and not in an
  // archived or legacy session, which keeps its own.
  const explicitTypes =
    dpb !== undefined &&
    offersExplicitDpb(dpb) &&
    (selection.parameterization ?? "explicit_fermi_v1") === "explicit_fermi_v1";
  const modelId = selection.model ?? "spb";
  const count = bandCount(modelId);
  // Kane + parabolic keeps its bands as a composition, with free types and one Kane band.
  const kane = modelId === KANE_PARABOLIC_MODEL;
  const model = models.find(({ id }) => id === modelId);
  const mode = fitModeOf(model, selection.fitMode);
  const values =
    mode === undefined
      ? {}
      : parameterValues(mode, parameters[mode.id], selection);
  // Explicit band types exist only for Fermi-energy DPB; archived and legacy DPB keep theirs.
  const fixedTypes =
    !kane && count === 2 && selection.parameterization !== "explicit_fermi_v1";
  const composition = compositionBands(selection);
  const types: readonly (BandType | null)[] =
    count === 1
      ? [singleBandType(values.band_mass)]
      : count === 2 && !kane
        ? fixedTypes && selection.parameterization === undefined
          ? [null, null]
          : configurationTypes(selection.bandConfiguration ?? "vb_cb")
        : composition.map(({ type }) => type);
  const valleys =
    count === 2 && !kane
      ? [selection.band1Degeneracy, selection.band2Degeneracy]
      : composition.map((band) => band.valleys);
  const shapes: readonly BandShape[] =
    count === 1
      ? [shapeOf(modelId)]
      : kane
        ? composition.map(({ shape }) => shape ?? "parabolic")
        : types.map(() => "parabolic");
  // Two bands take a Kane band where explicit types exist and the API offers Kane + parabolic.
  const kaneOffered =
    count === 1
      ? available.has(modelForBands(1, "kane"))
      : count === 2 &&
        available.has(KANE_PARABOLIC_MODEL) &&
        (kane || explicitTypes);

  /**
   * The bands as `bandEdit` reads them, where the session's values have the names it knows: one
   * band, explicit DPB and band compositions. Archived and legacy DPB keep their own way.
   */
  const editable: Band[] | null =
    fixedTypes || types.some((type) => type === null)
      ? null
      : types.map((type, at) => ({
          type: type ?? "vb",
          shape: shapes[at] ?? "parabolic",
          valleys: count === 1 ? 1 : (valleys[at] ?? 1),
        }));
  /** An edit the models can take: explicit DPB only where the API offers it. */
  const usable = (edit: BandEdit | null) =>
    edit !== null &&
    available.has(edit.model) &&
    (edit.model !== "dpb" || explicitTypes)
      ? edit
      : null;

  /** The new bands, then each band's values in the new model's names, in its current mode. */
  const apply = (edit: BandEdit) => {
    const before = useSessionStore.getState();
    const typed =
      before.selection.fitMode === null
        ? new Set<string>()
        : typedIn(before, before.selection.fitMode);
    switchTo(edit.model, selectionOf(edit));
    const state = useSessionStore.getState();
    const fitMode = state.selection.fitMode;
    if (fitMode === null) return;
    // An added band's own values go, so that it starts from the model's defaults.
    const kept = Object.fromEntries(
      Object.entries(state.parameters[fitMode] ?? {}).filter(
        ([name]) => !edit.fresh.includes(name),
      ),
    );
    const values = { ...kept, ...edit.values };
    for (const name of typedIn(state, fitMode)) {
      if (!(name in edit.values)) typed.add(name);
    }
    // Values worked out from the old bands are no one's choice, unless the user typed that one.
    state.setParameters(
      fitMode,
      values,
      Object.keys(values).filter((name) => !typed.has(name)),
    );
  };

  /** Two bands as a composition, with the Kane band at `kaneAt`. */
  const twoBands = (kaneAt: number): CompositionBand[] =>
    types.slice(0, 2).map((type, at) => ({
      type: type ?? (at === 0 ? "vb" : "cb"),
      valleys: valleys[at] ?? 1,
      shape: at === kaneAt ? "kane" : "parabolic",
    }));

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
    } else if (count === 2 && !kane) {
      const first = types[0] ?? "vb";
      const second = types[1] ?? "cb";
      const configuration =
        index === 0
          ? configurationOf(type, second)
          : configurationOf(first, type);
      if (configuration !== null)
        setSelection({ bandConfiguration: configuration });
    } else {
      const next = composition.map((band, at) =>
        at === index ? { ...band, type } : band,
      );
      setSelection({ bands: next });
      if (kane) fillOneType(next);
    }
  };

  /**
   * Two Kane + parabolic bands of one type need E_F inside band 1 to have carriers at all: as for
   * one band, E_F and its custom bounds move to that side.
   */
  const fillOneType = (next: readonly CompositionBand[]) => {
    const [first, second] = next;
    if (
      first === undefined ||
      second === undefined ||
      first.type !== second.type
    )
      return;
    const state = useSessionStore.getState();
    const current = models.find(({ id }) => id === state.selection.model);
    const currentMode = fitModeOf(current, state.selection.fitMode);
    if (currentMode === undefined) return;
    const values = parameterValues(
      currentMode,
      state.parameters[currentMode.id],
      state.selection,
    );
    const fermi = values.fermi_energy;
    if (fermi === undefined || fermi === 0) return;
    const offset = values["b2.edge_offset_k"] ?? 0;
    // E_F fills a CB above its lower edge, and a VB below its upper one.
    const fills =
      first.type === "cb"
        ? fermi > Math.min(0, offset)
        : fermi < Math.max(0, offset);
    if (fills) return;
    state.setParameter(currentMode.id, "fermi_energy", -fermi);
    const bounds = state.customBounds[currentMode.id]?.fermi_energy;
    if (bounds !== undefined)
      state.setCustomBounds(
        currentMode.id,
        "fermi_energy",
        mirroredBounds(bounds),
      );
  };

  const setValleys = (index: number, value: number) => {
    if (count === 2 && !kane)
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

  /** Archived and legacy DPB sessions keep their own bands, as before the cards. */
  const addKeptBand = () => {
    const [first, second] = types;
    if (count === 1) {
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
          { type: first ?? "vb", valleys: valleys[0] ?? 1 },
          { type: second ?? "cb", valleys: valleys[1] ?? 1 },
          { type: second === "vb" ? "cb" : "vb", valleys: 1 },
        ],
      });
    }
  };

  const addOne = () => {
    const edit = usable(
      editable === null
        ? null
        : addBand(modelId, editable, values, selection.scattering),
    );
    if (edit === null) addKeptBand();
    else apply(edit);
  };

  /** Two bands back to explicit DPB, which orders VB before CB. */
  const toParabolicPair = () => {
    const [first, second] = types;
    const inOrder = configurationOf(first ?? "vb", second ?? "cb");
    const [n1, n2] =
      inOrder === null ? [valleys[1], valleys[0]] : [valleys[0], valleys[1]];
    switchTo("dpb", {
      parameterization: "explicit_fermi_v1",
      bandConfiguration: inOrder ?? "vb_cb",
      band1Degeneracy: n1 ?? 1,
      band2Degeneracy: n2 ?? 1,
    });
  };

  const setShape = (index: number, shape: BandShape) => {
    if (count === 1) {
      const kept = types[0] ?? null;
      switchTo(modelForBands(1, shape));
      applySingleType(kept);
    } else if (shape === "kane" && !kane) {
      switchTo(KANE_PARABOLIC_MODEL, { bands: twoBands(index) });
    } else if (shape === "kane") {
      // One Kane band at most: choosing another moves it.
      setSelection({ bands: twoBands(index) });
    } else if (kane && shapes[index] === "kane") {
      toParabolicPair();
    }
  };

  /** Archived and legacy DPB go back to one band as it was left, which keeps its own values. */
  const removeKeptBand = () => {
    switchTo(modelForBands(1, shapes[0] ?? "parabolic"));
  };

  const remove = (index: number) => {
    const edit = usable(
      editable === null
        ? null
        : removeBand(modelId, editable, values, selection.scattering, index),
    );
    if (edit === null) removeKeptBand();
    else if (edit.newReference === null) apply(edit);
    else setPending({ band: index + 1, edit });
  };

  const atLimit = count >= MAX_BANDS;
  const addReason = atLimit
    ? card.bandLimit(MAX_BANDS)
    : !available.has(modelForBands(count + 1, "parabolic"))
      ? card.bandLimit(count)
      : null;

  return (
    <div className="flex flex-col gap-2">
      {types.map((type, index) => {
        const number = index + 1;
        const shape = shapes[index] ?? "parabolic";
        const shown = count === 1 ? null : (valleys[index] ?? 1);
        const removeReason = count <= 1 ? card.lastBand : null;
        return (
          <section
            key={index}
            aria-label={compositionText.band(number)}
            className="flex flex-col gap-2 rounded-md border p-2"
          >
            <div className="flex items-center gap-1.5">
              <span
                aria-hidden="true"
                className="size-2.5 shrink-0 rounded-full"
                style={{ backgroundColor: colorVar(bandColor(index)) }}
              />
              <span className="flex-1 text-[13px] font-semibold whitespace-nowrap">
                {compositionText.band(number)}
              </span>
              {shown !== null && (
                <>
                  <span
                    aria-hidden="true"
                    className="text-[13px] text-muted-foreground"
                  >
                    N
                  </span>
                  <ValleyStepper
                    band={number}
                    value={shown}
                    invalid={invalid[index] === true}
                    errorId={errorId}
                    onInvalidChange={(next) => {
                      setInvalid((current) =>
                        current.map((value, at) =>
                          at === index ? next : value,
                        ),
                      );
                    }}
                    onCommit={(value) => {
                      setValleys(index, value);
                    }}
                  />
                </>
              )}
              <Explained reason={removeReason}>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="size-7 text-muted-foreground aria-disabled:opacity-50"
                  aria-label={card.remove(number)}
                  aria-disabled={removeReason !== null}
                  onClick={() => {
                    if (removeReason === null) remove(index);
                  }}
                >
                  <Trash2Icon aria-hidden="true" />
                </Button>
              </Explained>
            </div>
            <div className="grid grid-cols-2 gap-1.5">
              <ChoiceGroup
                label={text.bandType(number)}
                hideLabel
                segmented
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
                      !kane &&
                      configurationOf(
                        index === 0 ? option : (types[0] ?? "vb"),
                        index === 1 ? option : (types[1] ?? "cb"),
                      ) === null),
                }))}
              />
              <ChoiceGroup
                label={text.bandShape(number)}
                hideLabel
                segmented
                value={shape}
                onChange={(next) => {
                  setShape(index, next as BandShape);
                }}
                options={(["parabolic", "kane"] as const).map((option) => ({
                  id: option,
                  label: text.shapeShort[option],
                  ariaLabel: text.shapes[option],
                  ...(option === "kane" && !kaneOffered && count > 1
                    ? {
                        hint:
                          count >= MAX_BANDS
                            ? text.kaneThreeBands
                            : text.kaneUnavailable,
                      }
                    : {}),
                  disabled:
                    option === "kane"
                      ? !kaneOffered
                      : count === 1 && !available.has(modelForBands(1, option)),
                }))}
              />
            </div>
          </section>
        );
      })}
      {invalid.some(Boolean) && (
        <span id={errorId} role="alert" className="text-xs text-destructive">
          {count === 2 && !kane
            ? text.degeneracyInvalid
            : compositionText.valleysInvalid}
        </span>
      )}
      <Explained reason={addReason}>
        <Button
          type="button"
          variant="outline"
          className="h-8 w-full border-dashed bg-muted/50 text-[13px] font-medium aria-disabled:opacity-50"
          aria-disabled={addReason !== null}
          onClick={() => {
            if (addReason === null) addOne();
          }}
        >
          <PlusIcon aria-hidden="true" />
          {text.addBand}
        </Button>
      </Explained>
      <AlertDialog
        open={pending !== null}
        onOpenChange={(open) => {
          if (!open) setPending(null);
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              {card.newReference.title(pending?.band ?? 1)}
            </AlertDialogTitle>
            <AlertDialogDescription>
              {card.newReference.description(pending?.edit.newReference ?? 2)}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{card.newReference.cancel}</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => {
                if (pending !== null) apply(pending.edit);
                setPending(null);
              }}
            >
              {card.newReference.confirm}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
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
    // Kane + parabolic counts E_F and band 2 from band 1, whichever is Kane, and DPB and one band
    // from their own references, so values of one name would mean another state: it keeps its own.
    const carry =
      id !== KANE_PARABOLIC_MODEL && selection.model !== KANE_PARABOLIC_MODEL;
    chooseModel(
      id,
      settings,
      mode === undefined || to === undefined || !carry
        ? undefined
        : { from: mode, to },
    );
    // Compositions are the model alone, so the DPB settings stay for a way back.
    if (next.id === THREE_BAND_MODEL || next.id === KANE_PARABOLIC_MODEL)
      setSelection({
        bands: compositionBands({ ...selection, model: next.id }),
      });
    else if (offersExplicitDpb(next))
      setSelection({
        parameterization: selection.parameterization ?? "explicit_fermi_v1",
        bandConfiguration: selection.bandConfiguration ?? "vb_cb",
      });
    if (Object.keys(then).length > 0) setSelection(then);
  }

  return (
    <div className="mt-3 flex flex-col gap-2">
      <BandCards models={models} switchTo={switchTo} />
      {offersExplicitDpb(model) && <ExplicitDpbControls />}

      {/* The fit settings, each under its name. */}
      <div className="flex flex-col gap-3 border-t pt-3">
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
        {disabledModes.map((disabled) => (
          <span key={disabled.id} className="text-xs text-muted-foreground">
            {`${modeLabel(disabled)}: ${disabledReason(disabled)}`}
          </span>
        ))}

        {mode !== undefined && mode.scattering.length > 0 && (
          <Group label={text.scattering}>
            <Select
              value={
                selection.scattering === null
                  ? ""
                  : bulkLaw(selection.scattering, mode.scattering)
              }
              onValueChange={(base) => {
                // The switch stays on where the new law has grain boundaries too.
                const on = hasGrainBoundaries(
                  selection.scattering,
                  mode.scattering,
                );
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
            {mode.scattering.some(
              (id) => bulkLaw(id, mode.scattering) !== id,
            ) && (
              <GrainBoundarySwitch
                scattering={selection.scattering}
                offered={mode.scattering}
                onChange={(scattering) => {
                  setSelection({ scattering });
                }}
              />
            )}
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
    </div>
  );
}

/**
 * The model the bands make, by its abbreviation; hover or focus says what it stands for, which a
 * screen reader hears as its description.
 */
function ModelBadge({ label, name }: { label: string; name: string | null }) {
  const badge = (
    <Badge
      variant="outline"
      tabIndex={name === null ? undefined : 0}
      className="rounded-full font-mono text-xs text-foreground outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
    >
      {label}
    </Badge>
  );
  if (name === null) return badge;
  return (
    <Tooltip>
      <TooltipTrigger asChild>{badge}</TooltipTrigger>
      <TooltipContent>{name}</TooltipContent>
    </Tooltip>
  );
}

/** Which fit can run: all of it comes from the model descriptions of the API. */
export function ModelPanel() {
  const { data, isPending, isError } = useModels();
  const models = data?.models;
  const selected = useSessionStore((state) => state.selection.model);
  const selectedBands = useSessionStore((state) => state.selection.bands);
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
          <ModelBadge
            label={modelLabel(selected, selectedBands)}
            name={modelName(selected, selectedBands)}
          />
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
