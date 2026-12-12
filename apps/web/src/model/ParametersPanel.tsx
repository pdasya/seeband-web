import { heldForFit } from "@/model/explicitDpb";
import { InfoIcon, LockIcon, LockOpenIcon } from "lucide-react";
import { useId, useMemo, useState } from "react";

import { useDpbParameterDomain, useModels } from "@/api/queries";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Slider } from "@/components/ui/slider";
import { Toggle } from "@/components/ui/toggle";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { formatNumber } from "@/lib/numbers";
import { cn } from "@/lib/utils";
import {
  coreToDisplay,
  displayToCore,
  bandType,
  entryRange,
  parameterSymbol,
  parameterValues,
  isShownValue,
  shownValue,
  sliderStep,
  steppedDisplayValue,
  tidy,
  typedDisplayValue,
  visibleParameters,
  withCustomRange,
  type ParameterDescription,
} from "@/model/parameters";
import { BoundsEditor } from "@/model/BoundsEditor";
import { fitAssumptions } from "@/model/fitAssumptions";
import { useFitMotion, useGlidingValues } from "@/model/useGlide";
import {
  fitModeOf,
  modelLabel,
  type FitModeDescription,
  defaultHeld,
  heldOf,
} from "@/model/selection";
import { isFitActive, useSessionStore, type Selection } from "@/session/store";
import { Panel } from "@/shell/layout";
import { STRINGS } from "@/strings";
import { plainSubscripts, Subscripted } from "@/lib/subscripts";

const { parameters: text } = STRINGS;

function hint({
  name,
  meaning,
  display_unit: unit,
}: ParameterDescription): string {
  const special = text.hints[name];
  if (special !== undefined) {
    return special;
  }
  const known: Record<string, string> = text.units;
  const shown = known[unit] ?? unit;
  return shown === "" ? meaning : `${meaning}, ${shown}`;
}

// Arrows move by one step, Page keys by ten, and so do Shift and an arrow, as in the slider itself.
const KEY_STEPS: Readonly<Record<string, number>> = {
  ArrowRight: 1,
  ArrowUp: 1,
  ArrowLeft: -1,
  ArrowDown: -1,
  PageUp: 10,
  PageDown: -10,
};

function ParameterControl({
  parameter,
  value,
  disabled,
  onChange,
  held,
  limit,
  cue,
}: {
  parameter: ParameterDescription;
  /** While a fit moves the values, as it would overwrite a change. */
  disabled: boolean;
  /** In core units. */
  value: number;
  onChange: (value: number) => void;
  /** For a fitted parameter: whether a fit keeps it at its value, and how to change that. */
  held?: { value: boolean; onChange: (held: boolean) => void } | undefined;
  /** Where the model has a finite chemical potential, when that limits this control. */
  limit?: string | null | undefined;
  /**
   * What the current values leave undetermined about this parameter: null for none yet, and
   * undefined for a parameter that never has one.
   */
  cue?: string | null | undefined;
}) {
  const id = useId();
  const hintId = useId();
  const errorId = useId();
  // Text only while it is being typed, or while it cannot be used.
  const [draft, setDraft] = useState<string | null>(null);
  const [invalid, setInvalid] = useState(false);
  const [hintOpen, setHintOpen] = useState(false);
  const { minimum, maximum } = parameter.display_range;
  // A typed value may go past the slider where the description allows, as the fixed SPB mass.
  const entry = entryRange(parameter);
  const label = text.labels[parameter.name] ?? parameterSymbol(parameter.name);
  const displayed = tidy(coreToDisplay(parameter, value));
  const band = bandType(parameter, value);
  // A value moved from elsewhere, such as by a fit, ends what was being typed.
  const [typedOver, setTypedOver] = useState(displayed);
  if (typedOver !== displayed) {
    setTypedOver(displayed);
    setDraft(null);
    setInvalid(false);
  }

  const commitDraft = () => {
    if (draft === null) {
      return;
    }
    const typed = typedDisplayValue(parameter, draft);
    setInvalid(typed === null);
    if (typed !== null) {
      setDraft(null);
      // An unchanged number keeps the value as it is, to the last bit, and any result.
      if (!isShownValue(parameter, displayed, typed)) {
        onChange(displayToCore(parameter, typed));
      }
    }
  };
  const setDisplayed = (next: number) => {
    setDraft(null);
    setInvalid(false);
    onChange(displayToCore(parameter, next));
  };

  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center justify-between gap-3">
        <div className="flex min-w-0 flex-wrap items-center gap-x-1 gap-y-1">
          <label htmlFor={id} className="text-[13px] font-medium">
            <Subscripted text={label} />
          </label>
          {/* Hover and focus open it, and so does a tap, as a touch screen has no hover. */}
          <Tooltip open={hintOpen} onOpenChange={setHintOpen}>
            <TooltipTrigger asChild>
              <button
                type="button"
                aria-label={plainSubscripts(text.about(label))}
                onClick={(event) => {
                  // The trigger would close it on a click.
                  event.preventDefault();
                  setHintOpen(true);
                }}
                className="-m-1 inline-flex size-6 items-center justify-center rounded-full text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50"
              >
                <InfoIcon className="size-3.5" aria-hidden="true" />
              </button>
            </TooltipTrigger>
            <TooltipContent className="max-w-64">
              <Subscripted text={hint(parameter)} />
            </TooltipContent>
          </Tooltip>
          {band !== null && (
            // Blue for electrons and red for holes, as band types are usually drawn.
            <Badge
              variant={band.conduction ? "info" : "outline"}
              className={cn(
                "px-1 py-0 text-[10px]",
                !band.conduction &&
                  "border-destructive-border bg-destructive-background text-destructive-foreground",
              )}
              title={band.name}
            >
              <span aria-hidden="true">{band.short}</span>
              <span className="sr-only">{band.name}</span>
            </Badge>
          )}
          {parameter.role === "fixed" && (
            <Badge variant="secondary">{text.fixed}</Badge>
          )}
          {held?.value === true && (
            <Badge variant="secondary">{text.held}</Badge>
          )}
        </div>
        {/* The value stays editable while held: it is the value the fit keeps. */}
        {/* A span triggers the tooltip: as the trigger, the Toggle would take the tooltip's
            data-state and lose its pressed style, and while a fit disables it, it takes no hover. */}
        {held !== undefined && (
          <Tooltip>
            <TooltipTrigger asChild>
              <span className="ml-auto inline-flex">
                <Toggle
                  variant="outline"
                  size="sm"
                  className="size-7 min-w-7"
                  disabled={disabled}
                  pressed={held.value}
                  onPressedChange={held.onChange}
                  aria-label={plainSubscripts(text.hold(label))}
                >
                  {held.value ? (
                    <LockIcon aria-hidden="true" />
                  ) : (
                    <LockOpenIcon aria-hidden="true" />
                  )}
                </Toggle>
              </span>
            </TooltipTrigger>
            <TooltipContent className="max-w-64">
              {held.value ? text.heldByYou : text.eligibleToFit}
            </TooltipContent>
          </Tooltip>
        )}
        {/* Set by the mode: closed, and focusable so that its reason can be read, but not a toggle. */}
        {parameter.role === "fixed" && (
          <Tooltip>
            <TooltipTrigger asChild>
              <button
                type="button"
                aria-disabled="true"
                aria-label={plainSubscripts(text.setByMode(label))}
                onClick={(event) => {
                  event.preventDefault();
                }}
                className="ml-auto inline-flex size-7 min-w-7 cursor-not-allowed items-center justify-center rounded-md border bg-muted text-muted-foreground outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
              >
                <LockIcon className="size-4" aria-hidden="true" />
              </button>
            </TooltipTrigger>
            <TooltipContent className="max-w-64">
              {text.setByModeHint}
            </TooltipContent>
          </Tooltip>
        )}
        <Input
          id={id}
          disabled={disabled}
          // As a text field, it shows the same format everywhere. Some keypads for decimals have no minus.
          inputMode={minimum < 0 ? "text" : "decimal"}
          autoComplete="off"
          aria-describedby={invalid ? `${hintId} ${errorId}` : hintId}
          className="h-7 w-28 flex-none text-right font-mono text-[13px]"
          aria-invalid={invalid}
          title={formatNumber(displayed)}
          value={draft ?? formatNumber(shownValue(parameter, displayed))}
          onChange={(event) => {
            setDraft(event.target.value);
            setInvalid(false);
          }}
          onBlur={commitDraft}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              commitDraft();
            }
          }}
        />
      </div>
      {/* The tooltip shows it on demand, and the field keeps it as its description. */}
      <span id={hintId} className="sr-only">
        {plainSubscripts(hint(parameter))}
      </span>
      <Slider
        aria-label={plainSubscripts(label)}
        disabled={disabled}
        min={minimum}
        max={maximum}
        step={sliderStep(parameter)}
        // A fit can end outside the control's range, and the number shows where.
        value={[Math.min(maximum, Math.max(minimum, displayed))]}
        onValueChange={([next]) => {
          if (next !== undefined && next !== displayed) {
            setDisplayed(next);
          }
        }}
        onKeyDown={(event) => {
          const steps = KEY_STEPS[event.key];
          if (steps !== undefined) {
            event.preventDefault();
            const multiplier = event.shiftKey && Math.abs(steps) === 1 ? 10 : 1;
            const next = steppedDisplayValue(
              parameter,
              displayed,
              steps * multiplier,
            );
            if (next !== displayed) {
              setDisplayed(next);
            }
          }
        }}
      />
      <div className="flex justify-between font-mono text-[11px] text-muted-foreground">
        <span>{formatNumber(shownValue(parameter, minimum))}</span>
        <span>{formatNumber(shownValue(parameter, maximum))}</span>
      </div>
      {limit != null && (
        <p className="m-0 text-xs text-muted-foreground">
          <Subscripted text={limit} />
        </p>
      )}
      {/* Mounted only for a field that can have a cue, so that it is announced when it fills. */}
      {cue !== undefined && (
        <p
          role="status"
          className="m-0 text-xs text-muted-foreground empty:hidden"
        >
          {cue !== null && <Subscripted text={cue} />}
        </p>
      )}
      {invalid && (
        <span id={errorId} role="alert" className="text-xs text-destructive">
          <Subscripted
            text={`${label}: ${text.outOfRange(
              formatNumber(shownValue(parameter, entry.minimum)),
              formatNumber(shownValue(parameter, entry.maximum)),
            )}`}
          />
        </span>
      )}
    </div>
  );
}

/** The admissible E_F of explicit bands of one type, from the server, as text. */
function useFermiLimit(
  mode: FitModeDescription | undefined,
  values: Readonly<Record<string, number>>,
  selection: Selection,
): string | null {
  const energy = mode?.parameters.find(({ name }) => name === "fermi_energy");
  const configuration = selection.bandConfiguration;
  const asked =
    selection.parameterization === "explicit_fermi_v1" &&
    energy !== undefined &&
    configuration !== undefined &&
    configuration !== "vb_cb" &&
    values.band_offset_k !== undefined &&
    values.mass_ratio !== undefined;
  const { data } = useDpbParameterDomain(
    asked
      ? {
          name: "fermi_energy",
          band_configuration: configuration,
          // The E_F interval depends only on the other values; a constant keeps one cache entry.
          fermi_energy: 0,
          band_offset_k: values.band_offset_k as number,
          mass_ratio: values.mass_ratio as number,
          band_1_degeneracy: selection.band1Degeneracy,
          band_2_degeneracy: selection.band2Degeneracy,
        }
      : null,
  );
  if (!asked || data === undefined || data.empty) return null;
  // Four digits, rounded into the admissible side, so a value beside the edge never looks allowed.
  const shown = (core: number, round: (value: number) => number) => {
    const value = coreToDisplay(energy, core);
    const scale =
      value === 0 ? 1 : 10 ** (3 - Math.floor(Math.log10(Math.abs(value))));
    return `${formatNumber(round(value * scale) / scale)} ${unitOf(energy)}`.trim();
  };
  if (data.upper != null) return text.fermiBelow(shown(data.upper, Math.floor));
  if (data.lower != null) return text.fermiAbove(shown(data.lower, Math.ceil));
  return null;
}

// Energies are shown in K or eV, which read the same in any language.
function unitOf({ display_unit: unit }: ParameterDescription): string {
  return unit === "K" || unit === "eV" ? unit : "";
}

// The known issues of a live calculation that put E_F in a gap between bands of both types, where
// every E_F gives the same curves: DPB's, and that of three bands and of Kane + parabolic.
export const FERMI_IN_GAP = [
  "fermi_energy_in_gap",
  "three_band_fermi_energy_in_gap",
];

/** Whether only Seebeck data fit a model of two or three bands, which can leave them undetermined. */
export function multibandSeebeckOnly(mode: {
  quantities: readonly string[];
  band_2_edge?: string | null | undefined;
}): boolean {
  return (
    mode.band_2_edge != null &&
    mode.quantities.length === 1 &&
    mode.quantities[0] === "seebeck"
  );
}

/** The parameters of the chosen fit mode. All of them come from its description. */
export function ParametersPanel({
  liveIssues = [],
}: {
  /**
   * The known issues of the live curves, only while they answer the values on screen: none while
   * a newer request is on its way or the last one failed.
   */
  liveIssues?: readonly string[];
} = {}) {
  const { data } = useModels();
  const selection = useSessionStore((state) => state.selection);
  const saved = useSessionStore((state) => state.parameters);
  const setParameter = useSessionStore((state) => state.setParameter);
  const resets = useSessionStore((state) => state.parameterResets);
  const customBounds = useSessionStore((state) => state.customBounds);
  const held = useSessionStore((state) => state.held);
  const setHeld = useSessionStore((state) => state.setHeld);
  const setSelection = useSessionStore((state) => state.setSelection);
  const active = useSessionStore((state) => isFitActive(state.fit));
  const carried = useSessionStore((state) => state.carryNotice);

  const model = data?.models.find(({ id }) => id === selection.model);
  const mode = fitModeOf(model, selection.fitMode);
  const savedOfMode = mode === undefined ? undefined : saved[mode.id];
  const values = useMemo(
    () =>
      mode === undefined ? {} : parameterValues(mode, savedOfMode, selection),
    [mode, savedOfMode, selection],
  );
  // While a fit runs, the locked values and sliders glide to each iteration instead of jumping.
  // Once it ends they show the stored values at once, as the controls unlock.
  const shownValues = useGlidingValues(values, useFitMotion({ tail: false }));
  const fermiLimit = useFermiLimit(mode, values, selection);
  // A fitted parameter's control spans the bounds a fit uses, the user's or the description's, as
  // the desktop range of a control can be far inside them, so a fit could end past its slider.
  const fitRanges = new Map(
    mode === undefined
      ? []
      : fitAssumptions({ selection, customBounds }, mode).bounds.map(
          ({ parameter, bounds }) => [parameter.name, bounds] as const,
        ),
  );
  // Said after a change of model, as values that follow from the other model are easy to miss.
  const notice =
    carried === null
      ? null
      : [
          text.carried(
            carried.names.map(parameterSymbol).join(", "),
            modelLabel(carried.fromModel),
          ),
          ...(carried.names.includes("fermi_energy")
            ? [text.fermiReference]
            : []),
        ].join(" ");

  return (
    <Panel
      title={text.title}
      action={
        mode !== undefined && (
          <BoundsEditor mode={mode} scattering={selection.scattering} />
        )
      }
    >
      <p
        role="status"
        className="m-0 text-xs text-muted-foreground empty:hidden"
      >
        <Subscripted text={notice} />
      </p>
      {mode !== undefined && multibandSeebeckOnly(mode) && (
        <p className="mt-2 mb-0 rounded-md border px-3 py-2 text-xs text-muted-foreground">
          {text.multibandSeebeckCaution}
        </p>
      )}
      {mode !== undefined && (
        <div className="mt-2 flex flex-col gap-3">
          {visibleParameters(mode, selection.scattering).map((parameter) => (
            <ParameterControl
              // A new mode or a reset starts its fields again.
              key={`${mode.id}:${parameter.name}:${String(resets)}`}
              disabled={active}
              parameter={withCustomRange(
                parameter,
                fitRanges.get(parameter.name),
              )}
              value={
                shownValues[parameter.name] ?? parameter.core_range.default
              }
              limit={parameter.name === "fermi_energy" ? fermiLimit : null}
              cue={
                parameter.name !== "fermi_energy" || !multibandSeebeckOnly(mode)
                  ? undefined
                  : liveIssues.some((id) => FERMI_IN_GAP.includes(id))
                    ? text.fermiInGap
                    : null
              }
              onChange={(value) => {
                setParameter(mode.id, parameter.name, value);
              }}
              held={
                parameter.role === "fitted"
                  ? {
                      value: heldForFit(selection, heldOf(held, mode)).includes(
                        parameter.name,
                      ),
                      onChange: (next) => {
                        if (
                          selection.parameterization !== undefined &&
                          parameter.name === "m1"
                        )
                          setSelection({ fitAbsoluteMass: !next });
                        setHeld(
                          mode.id,
                          parameter.name,
                          next,
                          defaultHeld(mode),
                        );
                      },
                    }
                  : undefined
              }
            />
          ))}
        </div>
      )}
    </Panel>
  );
}
