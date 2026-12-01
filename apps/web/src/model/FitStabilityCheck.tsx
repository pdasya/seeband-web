import { useEffect, useRef, useState } from "react";
import type { components } from "@seeband/api-client";

import { apiClient } from "@/api/client";
import { ApiError } from "@/api/errors";
import { streamFitStability, type FitStabilityEvent } from "@/api/fitStream";
import { useModels } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { formatNumber } from "@/lib/numbers";
import { Subscripted } from "@/lib/subscripts";
import { sentRequestOf } from "@/model/fitRun";
import {
  coreToDisplay,
  parameterSymbol,
  parametersForScattering,
  tidy,
  type ParameterDescription,
} from "@/model/parameters";
import { fitModeOf } from "@/model/selection";
import { type FitResult, useSessionStore } from "@/session/store";
import { STRINGS } from "@/strings";

type Schemas = components["schemas"];
type FitStability = Schemas["FitStability"];
type Progress = Schemas["FitStabilityProgress"];

const text = STRINGS.fit.diagnostics.stability;

type Check =
  | { status: "idle" }
  | { status: "running"; progress: Progress | null }
  | { status: "done"; found: FitStability }
  | { status: "failed"; message: string };

/** The request of this result, sent from this tab or restored with it from a session file. */
function useRequestOf(result: FitResult): Schemas["FitApiRequest"] | null {
  const restored = useSessionStore((state) => state.restored);
  return (
    sentRequestOf(result) ??
    (restored?.result === result ? restored.request : null) ??
    null
  );
}

function useDescriptions(): (name: string) => ParameterDescription | undefined {
  const { data: models } = useModels();
  const selection = useSessionStore((state) => state.selection);
  const mode = fitModeOf(
    models?.models.find(({ id }) => id === selection.model),
    selection.fitMode,
  );
  const parameters =
    mode === undefined
      ? []
      : parametersForScattering(mode, selection.scattering);
  return (name) => parameters.find((parameter) => parameter.name === name);
}

/** Profiles and fit-range stability of a converged verified fit, on request (P23). */
export function FitStabilityCheck({ result }: { result: FitResult }) {
  const request = useRequestOf(result);
  const describe = useDescriptions();
  const fitMode = useSessionStore((state) => state.selection.fitMode);
  const setParameters = useSessionStore((state) => state.setParameters);
  const [check, setCheck] = useState<Check>({ status: "idle" });
  const controller = useRef<AbortController | null>(null);

  useEffect(() => () => controller.current?.abort(), []);

  if (request === null || result.status !== "converged") {
    return null;
  }

  // A number in the unit the parameter's control shows, with K or eV named.
  const shown = (name: string, value: number, signed = false): string => {
    const parameter = describe(name);
    const display =
      parameter === undefined ? value : tidy(coreToDisplay(parameter, value));
    const unit =
      parameter?.display_unit === "K" || parameter?.display_unit === "eV"
        ? ` ${parameter.display_unit}`
        : "";
    const number = formatNumber(Number(display.toPrecision(4)));
    return `${signed && display > 0 ? "+" : ""}${number}${unit}`;
  };

  const start = async () => {
    controller.current?.abort();
    const own = new AbortController();
    controller.current = own;
    setCheck({ status: "running", progress: null });
    const values = Object.fromEntries(
      Object.entries(result.parameters).filter(
        (entry): entry is [string, number] => entry[1] !== null,
      ),
    );
    try {
      let last: FitStabilityEvent | null = null;
      for await (const event of streamFitStability(
        apiClient,
        { ...request, values },
        own.signal,
      )) {
        last = event;
        if (event.type === "progress") {
          setCheck({ status: "running", progress: event });
        }
      }
      if (last?.type === "done") {
        setCheck({ status: "done", found: last.result });
      } else if (last?.type === "error") {
        setCheck({ status: "failed", message: last.error.message });
      }
    } catch (error) {
      if (own.signal.aborted) {
        return;
      }
      setCheck({
        status: "failed",
        message:
          error instanceof ApiError ? error.message : "The request failed",
      });
    }
  };

  return (
    <>
      <p>{text.hint}</p>
      <Button
        variant="outline"
        size="sm"
        disabled={check.status === "running"}
        onClick={() => void start()}
      >
        {check.status === "running" ? text.running : text.run}
      </Button>
      {check.status === "running" && check.progress !== null && (
        <p role="status">
          <Subscripted
            text={
              check.progress.step === "profile"
                ? text.progress.profile(
                    parameterSymbol(check.progress.parameter ?? ""),
                  )
                : text.progress[check.progress.step]
            }
          />
        </p>
      )}
      {check.status === "failed" && (
        <p role="status">{text.failed(check.message)}</p>
      )}
      {check.status === "done" && (
        <StabilityFindings
          found={check.found}
          shown={shown}
          onUseStart={(values) => {
            if (fitMode !== null) {
              setParameters(fitMode, values);
            }
          }}
        />
      )}
    </>
  );
}

export function StabilityFindings({
  found,
  shown,
  onUseStart,
}: {
  found: FitStability;
  shown: (name: string, value: number, signed?: boolean) => string;
  onUseStart: (values: Record<string, number>) => void;
}) {
  if (found.centre_status !== "converged") {
    return <p>{text.centreNotConverged(found.centre_status)}</p>;
  }
  const better = found.profiles.find((profile) => profile.better_start);
  return (
    <>
      {!found.complete && <p>{text.incomplete}</p>}
      <p>{text.subRangesTitle}</p>
      {found.sub_ranges.map((sub) => (
        <div key={sub.name}>
          <p>
            {text.subRange(
              text.subRangeName[sub.name],
              formatNumber(sub.min_temperature_k),
              formatNumber(sub.max_temperature_k),
              sub.skipped == null ? text.converged : text.skipped[sub.skipped],
            )}
          </p>
          {Object.entries(sub.by_parameter).map(([name, comparison]) => (
            <p key={name}>
              <Subscripted
                text={text.change(
                  parameterSymbol(name),
                  comparison.change == null
                    ? "—"
                    : shown(name, comparison.change, true),
                  [
                    text.findings[comparison.finding],
                    ...(comparison.ratio == null
                      ? []
                      : [
                          text.ratio(
                            formatNumber(Number(comparison.ratio.toFixed(1))),
                          ),
                        ]),
                  ].join(", "),
                )}
              />
            </p>
          ))}
        </div>
      ))}
      <p>
        <Subscripted
          text={
            found.range_dependent.length > 0
              ? text.rangeDependent(
                  found.range_dependent.map(parameterSymbol).join(", "),
                )
              : text.noRangeDependence
          }
        />
      </p>
      <p>{text.profilesTitle}</p>
      {found.profiles.length === 0 ? (
        <p>{text.noProfiles}</p>
      ) : (
        <p>{text.profilesNote}</p>
      )}
      {found.profiles.map((profile) => (
        <p key={profile.parameter}>
          <Subscripted
            text={text.profile(
              parameterSymbol(profile.parameter),
              profile.lower == null
                ? text.ends[profile.lower_end as keyof typeof text.ends]
                : shown(profile.parameter, profile.lower),
              profile.upper == null
                ? text.ends[profile.upper_end as keyof typeof text.ends]
                : shown(profile.parameter, profile.upper),
            )}
          />
        </p>
      ))}
      {better?.better_start != null &&
        better.lowest_delta_chi_square != null && (
          <>
            <p>
              <Subscripted
                text={text.betterStart(
                  parameterSymbol(better.parameter),
                  shown(
                    better.parameter,
                    better.better_start[better.parameter] ?? Number.NaN,
                  ),
                  formatNumber(
                    Number((-better.lowest_delta_chi_square).toPrecision(3)),
                  ),
                )}
              />
            </p>
            <p>{text.useStartHint}</p>
            <Button
              variant="outline"
              size="sm"
              onClick={() => onUseStart({ ...better.better_start })}
            >
              {text.useStart}
            </Button>
          </>
        )}
    </>
  );
}
