import { Fragment, memo, useMemo } from "react";

import {
  FIT_MODEL_STRINGS,
  fitModeOf,
  heldForFit,
  heldOf,
  parameterValues,
  type Selection,
  visibleParameters,
  withCustomRange,
} from "@entities/fit-model";
import {
  fitAssumptions,
  isFitActive,
  type SessionState,
  useModels,
  useSessionStore,
} from "@entities/session";
import { useFitMotion, useGlidingValues } from "@features/glide";
import type { Schema } from "@shared/api";
import { Panel } from "@shared/ui/layout";

import { BoundsEditor } from "./bounds-editor";
import { OffsetSlopeRow } from "./offset-slope";
import { ParameterControl } from "./parameter-control";

const { parameters: text } = FIT_MODEL_STRINGS;

type Mode = Schema<"FitModeResponse">;
type Store = SessionState;

/**
 * A fitted parameter's control spans the bounds a fit uses, the user's or the description's, as
 * the desktop range of a control can be far inside them, so a fit could end past its slider.
 */
const fitRangesOf = ({
  mode,
  selection,
  customBounds,
}: {
  mode: Mode | undefined;
  selection: Selection;
  customBounds: Store["customBounds"];
}) =>
  new Map(
    mode === undefined
      ? []
      : fitAssumptions({ selection, customBounds }, mode).bounds.map(
          ({ parameter, bounds }) => [parameter.name, bounds] as const,
        ),
  );

const heldControl = ({
  parameter,
  mode,
  modes,
  selection,
  held,
  setHeld,
  setSelection,
}: {
  parameter: Schema<"ParameterResponse">;
  mode: Mode;
  modes: readonly Mode[];
  selection: Selection;
  held: Store["held"];
  setHeld: Store["setHeld"];
  setSelection: Store["setSelection"];
}) =>
  parameter.role === "fitted"
    ? {
        value: heldForFit(selection, heldOf(held, mode)).includes(
          parameter.name,
        ),
        onChange: (next: boolean) => {
          // Only S + ρ + R_H fits m₁; S and S + ρ always hold it.
          if (
            selection.parameterization !== undefined &&
            parameter.name === "m1" &&
            mode.id === "dpb_s_rho_rh"
          ) {
            setSelection({ fitAbsoluteMass: !next });
          }
          setHeld(mode.id, parameter.name, next, modes);
        },
      }
    : undefined;

const ParameterList = ({
  mode,
  model,
  shownValues,
  fitRanges,
}: {
  mode: Mode;
  model: Schema<"ModelResponse"> | undefined;
  shownValues: Readonly<Record<string, number>>;
  fitRanges: ReturnType<typeof fitRangesOf>;
}) => {
  const selection = useSessionStore((state) => state.selection);
  const setParameter = useSessionStore((state) => state.setParameter);
  const resets = useSessionStore((state) => state.parameterResets);
  const held = useSessionStore((state) => state.held);
  const setHeld = useSessionStore((state) => state.setHeld);
  const setSelection = useSessionStore((state) => state.setSelection);
  const active = useSessionStore((state) => isFitActive(state.fit));

  return (
    <div className="mt-2 flex flex-col gap-3">
      {visibleParameters(mode, selection.scattering).map((parameter) => (
        <Fragment key={`${mode.id}:${parameter.name}:${String(resets)}`}>
          <ParameterControl
            disabled={active}
            parameter={withCustomRange(
              parameter,
              fitRanges.get(parameter.name),
            )}
            model={model?.id}
            law={selection.scattering ?? mode.default_scattering ?? null}
            offered={mode.scattering}
            value={shownValues[parameter.name] ?? parameter.core_range.default}
            onChange={(value) => {
              setParameter(
                mode.id,
                parameter.name,
                value,
                model?.fit_modes ?? [],
              );
            }}
            held={heldControl({
              parameter,
              mode,
              modes: model?.fit_modes ?? [],
              selection,
              held,
              setHeld,
              setSelection,
            })}
          />
          {parameter.name === "band_offset_k" && <OffsetSlopeRow />}
        </Fragment>
      ))}
    </div>
  );
};

const ParametersPanelView = () => {
  const { data, isPending, isError } = useModels();
  const selection = useSessionStore((state) => state.selection);
  const saved = useSessionStore((state) => state.parameters);
  const customBounds = useSessionStore((state) => state.customBounds);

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
  const fitRanges = fitRangesOf({ mode, selection, customBounds });

  return (
    <Panel
      title={text.title}
      action={
        mode !== undefined && (
          <BoundsEditor mode={mode} scattering={selection.scattering} />
        )
      }
    >
      {/* The default model's controls, which arrive with the models: the space is kept for them,
          so that the panels below do not move when they come. */}
      {mode === undefined &&
        !isError &&
        (isPending || selection.model === null) && (
          <div aria-hidden="true" className="h-[427px]" />
        )}
      {mode !== undefined && (
        <ParameterList
          mode={mode}
          model={model}
          shownValues={shownValues}
          fitRanges={fitRanges}
        />
      )}
    </Panel>
  );
};

export const ParametersPanel = memo(ParametersPanelView);
