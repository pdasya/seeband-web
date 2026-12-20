import {
  AlertCircleIcon,
  PlayIcon,
  RotateCcwIcon,
  SparklesIcon,
  SquareIcon,
} from "lucide-react";
import type { KeyboardEvent } from "react";

import { Alert, AlertDescription } from "@components/ui/alert";
import { Badge } from "@components/ui/badge";
import { Button } from "@components/ui/button";
import { Subscripted } from "@lib/subscripts";
import { FitReview } from "@model/fit-review";
import {
  boundLimitedText,
  fitBadge,
  fitBlockerText,
  fitFailureText,
  missingDataText,
} from "@model/fit-status";
import { guessBadge, guessMessages } from "@model/guess-status";
import { traceOf } from "@model/iteration-trace";
import { IterationTrend } from "@model/iteration-trend";
import type { useFitControl } from "@model/use-fit-control";
import type { useGuess } from "@model/use-guess";
import { StatusBadge } from "@shell/status-badge";
import { STRINGS } from "@strings";

const { fit: text } = STRINGS;

type Control = ReturnType<typeof useFitControl>;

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
  const missing = badge === null ? missingDataText(control.blocker) : null;

  return (
    <>
      {/* A long status takes a second line rather than being cut off, as the row is narrow. */}
      {badge !== null && (
        <StatusBadge
          {...badge}
          className="min-w-0 shrink rounded-lg text-left leading-tight whitespace-normal"
        />
      )}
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

function blockerMessage(control: Control): string | null {
  if (control.active) {
    return null;
  }

  if (control.blocker === null) {
    return control.changedSinceAccepted ? text.review.again : null;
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
