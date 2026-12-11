import type { KeyboardEvent } from "react";
import {
  AlertCircleIcon,
  PlayIcon,
  RotateCcwIcon,
  SparklesIcon,
  SquareIcon,
} from "lucide-react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  boundLimited,
  boundLimitedText,
  fitBadge,
  fitBlockerText,
  fitFailureText,
  missingDataText,
} from "@/model/fitStatus";
import { FitReview } from "@/model/FitReview";
import { guessBadge, guessMessages } from "@/model/guessStatus";
import type { useFitControl } from "@/model/useFitControl";
import type { useGuess } from "@/model/useGuess";
import { StatusBadge } from "@/shell/StatusBadge";
import type { FitState } from "@/session/store";
import { parameterSymbol } from "@/model/parameters";
import { formatNumber } from "@/lib/numbers";
import { STRINGS } from "@/strings";
import { Subscripted } from "@/lib/subscripts";
import { FitStabilityCheck } from "@/model/FitStabilityCheck";
import { IdentifiabilityDetails } from "@/model/IdentifiabilityDetails";
import { engineReport, startText } from "@/model/engineSummary";
import { IterationTrend } from "@/model/IterationTrend";
import { traceOf } from "@/model/iterationTrace";

const { fit: text } = STRINGS;

type Control = ReturnType<typeof useFitControl>;

/** The badge, which changes with each iteration, and one quiet line that a screen reader reads. */
export function FitStatusBadge({
  control,
  guess,
}: {
  control: Control;
  guess: ReturnType<typeof useGuess>;
}) {
  const badge =
    guessBadge(guess.outcome, control.fit) ??
    fitBadge(control.fit, control.iterative);
  // Before any fit there is no status to show, only what keeps one from running.
  const missing = badge === null ? missingDataText(control.blocker) : null;
  return (
    <>
      {badge !== null && <StatusBadge {...badge} />}
      {/* Only while a fit runs or after a stop: after a result the badge says how it ended, and
          the Result panel keeps the log. */}
      {(control.fit.status === "running" ||
        control.fit.status === "stopped") && (
        <IterationTrend
          trace={traceOf(control.fit)}
          line={control.fit.status === "running"}
          shown={
            control.fit.status === "stopped" ? control.fit.kept : undefined
          }
        />
      )}
      {missing !== null && (
        <Badge variant="warning">
          <Subscripted text={missing} />
        </Badge>
      )}
      <span role="status" className="sr-only">
        {/* The detail of an ended fit, as its stop rule, but no running count, read at each step. */}
        {badge === null
          ? ""
          : badge.status === "running" || badge.detail === undefined
            ? STRINGS.status[badge.status]
            : `${STRINGS.status[badge.status]} ${badge.detail}`}
      </span>
    </>
  );
}

const BLOCKER_ID = "fit-blocker";

/**
 * Why Run fit cannot be pressed, in words, or that it first asks to accept the assumptions;
 * missing data show as a badge instead.
 */
function blockerMessage(control: Control): string | null {
  if (control.active) {
    return null;
  }
  if (control.blocker === null) {
    return control.changedSinceAccepted
      ? text.review.again
      : control.unreviewed
        ? text.review.pending
        : null;
  }
  return control.blocker.reason !== "missing_data"
    ? fitBlockerText(control.blocker)
    : null;
}

function ignoreHeldKey(event: KeyboardEvent) {
  if (event.repeat) {
    event.preventDefault();
  }
}

export function FitActions({
  control,
  guess,
}: {
  control: Control;
  guess: ReturnType<typeof useGuess>;
}) {
  return (
    <>
      <Button variant="ghost" size="sm" onClick={control.reset}>
        <RotateCcwIcon aria-hidden="true" />
        {text.reset}
      </Button>
      <Button
        variant="outline"
        size="sm"
        disabled={guess.disabled}
        title={guess.title}
        onClick={guess.run}
      >
        <SparklesIcon aria-hidden="true" />
        {text.guess}
      </Button>
      {control.active ? (
        <Button
          size="sm"
          onClick={(event) => {
            // Run turns into this in place, so the rest of a double click must not stop the fit.
            if (event.detail <= 1) {
              control.stop();
            }
          }}
          onKeyDown={ignoreHeldKey}
        >
          <SquareIcon aria-hidden="true" />
          {text.stop}
        </Button>
      ) : (
        <Button
          size="sm"
          disabled={control.blocker !== null}
          aria-describedby={
            blockerMessage(control) === null ? undefined : BLOCKER_ID
          }
          onClick={control.run}
          onKeyDown={ignoreHeldKey}
        >
          <PlayIcon aria-hidden="true" />
          {text.run}
        </Button>
      )}
      <FitReview
        review={control.review}
        onAccept={control.acceptAndRun}
        onCancel={control.cancelReview}
      />
    </>
  );
}

/** Why a fit cannot start, or what went wrong with the last one. */
export function FitMessages({
  control,
  guess,
}: {
  control: Control;
  guess: ReturnType<typeof useGuess>;
}) {
  const failure = fitFailureText(control.fit);
  const limited = boundLimitedText(control.fit);
  return (
    <>
      {guessMessages(guess.outcome).map((message) => (
        <p
          key={message}
          aria-live="polite"
          className="m-0 text-xs text-muted-foreground"
        >
          {message}
        </p>
      ))}
      {/* Always there, so a screen reader reads a new reason, and Run fit names it as its
          description. */}
      <p
        id={BLOCKER_ID}
        role="status"
        className="m-0 text-xs text-muted-foreground empty:hidden"
      >
        <Subscripted text={blockerMessage(control)} />
      </p>
      {limited !== null && (
        <Alert variant="warning">
          <AlertCircleIcon aria-hidden="true" />
          <AlertDescription>
            <Subscripted text={limited} />
          </AlertDescription>
        </Alert>
      )}
      <NumericalDiagnostics fit={control.fit} />
      {failure !== null && (
        <Alert variant="destructive">
          <AlertCircleIcon aria-hidden="true" />
          <AlertDescription>
            <Subscripted text={failure} />
          </AlertDescription>
        </Alert>
      )}
    </>
  );
}

/**
 * The engine's termination, "converged from start" or "converged from lhs[k]", in words. A
 * two-step fit reports "S step: …; other step: …": it reads as the other step's when the S step
 * converged.
 */
function engineTermination(termination: string, starts: number): string {
  const steps = /^S step: (.+); other step: (.+)$/.exec(termination);
  if (steps !== null) {
    if (!/^converged from /.test(steps[1] ?? ""))
      return text.diagnostics.otherTermination;
    return engineTermination(steps[2] ?? "", starts);
  }
  const from = /^converged from (.+)$/.exec(termination)?.[1];
  if (from === undefined) return text.diagnostics.otherTermination;
  const start = startText(from, starts);
  return text.diagnostics.engineTermination(
    from === "start" ? start : `from ${start}`,
  );
}

export function NumericalDiagnostics({ fit }: { fit: FitState }) {
  const diagnostics = fit.status === "done" ? fit.result.diagnostics : null;
  const reasons: Record<string, string> = text.diagnostics.terminationReasons;
  const limited = boundLimited(fit);
  const engine = engineReport(fit);
  return (
    <>
      {diagnostics != null && (
        <details className="text-xs text-muted-foreground">
          <summary>{text.diagnostics.title}</summary>
          <p>
            {text.diagnostics.termination(
              reasons[diagnostics.termination] ??
                (engine === null
                  ? text.diagnostics.otherTermination
                  : engineTermination(
                      diagnostics.termination,
                      engine.starts_requested,
                    )),
            )}
          </p>
          {/* The joint methods have no stages to agree. */}
          {fit.status === "done" &&
            fit.result.algorithm !== "joint-least-squares-v1" &&
            fit.result.algorithm !== "fit-engine-v1" && (
              <p>
                {diagnostics.stage_consistent
                  ? text.diagnostics.consistent
                  : text.diagnostics.inconsistent}
              </p>
            )}
          <p>
            {/* The engine counts its starts outside the model's domain where recoveries go. */}
            {engine === null
              ? text.diagnostics.effort(
                  diagnostics.evaluations,
                  diagnostics.recoveries,
                )
              : text.diagnostics.engineEffort(
                  diagnostics.evaluations,
                  engine.starts_outside_domain,
                )}
          </p>
          <p>{text.diagnostics.residualInputs}</p>
          {Object.entries(diagnostics.residuals).map(([quantity, residual]) => (
            <p key={quantity}>
              <Subscripted
                text={text.diagnostics.residual(
                  STRINGS.data.quantities[
                    quantity as keyof typeof STRINGS.data.quantities
                  ].symbol,
                  formatNumber(residual.rmse),
                  residual.unit,
                  residual.relative_l2 == null
                    ? text.diagnostics.unavailable
                    : formatNumber(residual.relative_l2),
                )}
              />
            </p>
          ))}
          {limited !== null && (
            <p>
              <Subscripted text={text.diagnostics.boundLimitedShort(limited)} />
            </p>
          )}
          {diagnostics.unidentified.length > 0 && (
            <p>
              <Subscripted
                text={text.diagnostics.unidentified(
                  diagnostics.unidentified.map(parameterSymbol).join(", "),
                )}
              />
            </p>
          )}
          {diagnostics.identifiability != null && (
            <>
              <IdentifiabilityDetails found={diagnostics.identifiability} />
              {/* The check refits stage by stage, so the API takes only verified fits. */}
              {fit.status === "done" &&
                fit.result.algorithm === "verified-sequential-v2" && (
                  <FitStabilityCheck result={fit.result} />
                )}
            </>
          )}
          <p>{text.diagnostics.notAssessed}</p>
        </details>
      )}
    </>
  );
}
