import { type LogStep, SESSION_STRINGS } from "@entities/session";
import { Subscripted } from "@shared/lib/subscripts";

const { results: text } = SESSION_STRINGS;

const Step = ({
  step,
  at,
  last,
}: {
  step: LogStep;
  at: number;
  last: boolean;
}) => (
  <li className="flex gap-3">
    <div className="flex flex-none flex-col items-center">
      <span
        aria-hidden="true"
        className={
          last
            ? "flex size-6 items-center justify-center rounded-full bg-primary text-xs font-semibold text-primary-foreground"
            : "flex size-6 items-center justify-center rounded-full border bg-muted text-xs font-semibold"
        }
      >
        {at + 1}
      </span>
      {!last && <span className="min-h-3 w-px flex-auto bg-border" />}
    </div>
    <div className="min-w-0 pb-4">
      <div className="font-medium">
        <Subscripted text={step.title} />
      </div>
      <div className="text-[13px] text-muted-foreground">
        <Subscripted text={step.text} />
      </div>
    </div>
  </li>
);

export const FitLog = ({ steps }: { steps: readonly LogStep[] }) => (
  <ol
    aria-label={text.log.title}
    className="m-0 mt-3 flex list-none flex-col p-0"
  >
    {steps.map((step, at) => (
      <Step
        key={step.title}
        step={step}
        at={at}
        last={at === steps.length - 1}
      />
    ))}
  </ol>
);
