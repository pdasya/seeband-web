import {
  AlertCircleIcon,
  PlayIcon,
  RotateCcwIcon,
  SparklesIcon,
  SquareIcon,
} from "lucide-react";
import type { KeyboardEvent } from "react";

import {
  boundLimitedText,
  fitBadge,
  fitBlockerText,
  fitFailureText,
  guessBadge,
  guessMessages,
  IterationTrend,
  missingDataText,
  NotDescribedBadge,
  notDescribedText,
  SESSION_STRINGS,
  traceOf,
} from "@entities/session";
import { FitReview, type useFitControl, type useGuess } from "@features/fit";
import { SHARED_STRINGS } from "@shared/config";
import { plainSubscripts, Subscripted } from "@shared/lib/subscripts";
import { Alert, AlertDescription } from "@shared/ui/alert";
import { Badge } from "@shared/ui/badge";
import { Button } from "@shared/ui/button";
import { StatusBadge } from "@shared/ui/status-badge";

const { fit: text } = SESSION_STRINGS;

type Control = ReturnType<typeof useFitControl>;

const FitTrend = ({ fit }: { fit: Control["fit"] }) =>
  (fit.status === "running" || fit.status === "stopped") && (
    <IterationTrend
      trace={traceOf(fit)}
      line={fit.status === "running"}
      shown={fit.status === "stopped" ? fit.kept : undefined}
    />
  );

const statusText = (
  badge: ReturnType<typeof guessBadge> | ReturnType<typeof fitBadge>,
): string =>
  badge === null
    ? ""
    : badge.status === "running" || badge.detail === undefined
      ? SHARED_STRINGS.status[badge.status]
      : `${SHARED_STRINGS.status[badge.status]} ${badge.detail}`;

const NARROW =
  "min-w-0 shrink rounded-lg text-left leading-tight whitespace-normal";

export const FitStatusBadge = ({
  control,
  guess,
}: {
  control: Control;
  guess: ReturnType<typeof useGuess>;
}) => {
  const badge =
    guessBadge(guess.outcome, control.fit) ??
    fitBadge(control.fit, control.iterative);
  const missing = badge === null ? missingDataText(control.blocker) : null;

  return (
    <>
      {/* A long status takes a second line rather than being cut off, as the row is narrow. */}
      {badge !== null && <StatusBadge {...badge} className={NARROW} />}
      <NotDescribedBadge fit={control.fit} className={NARROW} />
      {/* Only while a fit runs or after a stop: after a result the badge says how it ended, and
          the Result panel keeps the log. */}
      <FitTrend fit={control.fit} />
      {missing !== null && (
        <Badge variant="warning">
          <Subscripted text={missing} />
        </Badge>
      )}
      <span role="status" className="sr-only">
        {/* The detail of an ended fit, as its stop rule, but no running count, read at each step. */}
        {[
          statusText(badge),
          plainSubscripts(notDescribedText(control.fit) ?? ""),
        ]
          .filter(Boolean)
          .join(". ")}
      </span>
    </>
  );
};

const BLOCKER_ID = "fit-blocker";

const blockerMessage = (control: Control): string | null => {
  if (control.active) {
    return null;
  }

  if (control.blocker === null) {
    return control.changedSinceAccepted ? text.review.again : null;
  }

  return control.blocker.reason !== "missing_data"
    ? fitBlockerText(control.blocker)
    : null;
};

const ignoreHeldKey = (event: KeyboardEvent) => {
  if (event.repeat) {
    event.preventDefault();
  }
};

export const FitActions = ({
  control,
  guess,
}: {
  control: Control;
  guess: ReturnType<typeof useGuess>;
}) => (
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
      {guess.neural ? text.guessNeural : text.guess}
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

export const FitMessages = ({
  control,
  guess,
}: {
  control: Control;
  guess: ReturnType<typeof useGuess>;
}) => {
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
};
