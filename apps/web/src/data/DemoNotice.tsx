import { flushSync } from "react-dom";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { useDemoData } from "@/data/useDemoData";
import {
  QUANTITIES,
  holdsFiles,
  readsFiles,
  useSessionStore,
} from "@/session/store";
import { STRINGS } from "@/strings";
import { Subscripted } from "@/lib/subscripts";

const { data: text } = STRINGS;

/** What a demo says about itself, by the key the API gives. */
export function noticeText(messageKey: string): string {
  const known: Record<string, string> = text.demoNotices;
  return known[messageKey] ?? text.demoNoticeOther;
}

function Line({ children }: { children: string }) {
  return (
    <p className="m-0 text-xs text-muted-foreground">
      <Subscripted text={children} />
    </p>
  );
}

/** Loads the demo data, offered while no data are loaded or on their way. */
export function DemoTry() {
  const { wanted } = useDemoData();
  const hasFiles = useSessionStore(holdsFiles);
  const reading = useSessionStore(readsFiles);
  if (wanted || hasFiles || reading) return null;
  return (
    <Button
      variant="ghost"
      size="sm"
      className="text-blue-700 hover:text-blue-800"
      asChild
    >
      <Link to="/fit?demo=1">{text.demoTry}</Link>
    </Button>
  );
}

/** Says that demo data are not a measurement, for as long as any are in use. */
export function DemoNotice() {
  const { loading, failed } = useDemoData();
  const data = useSessionStore((state) => state.data);
  const hasFiles = useSessionStore(holdsFiles);
  const removeData = useSessionStore((state) => state.removeData);

  const demo = QUANTITIES.filter(
    (quantity) => data[quantity]?.source.kind === "demo",
  );
  const source = demo[0] === undefined ? undefined : data[demo[0]]?.source;

  return (
    <div className="flex flex-col gap-2 empty:hidden">
      {loading && (
        <p role="status" className="m-0 text-xs text-muted-foreground">
          {text.demoLoading}
        </p>
      )}
      {failed && !hasFiles && <Line>{text.demoFailed}</Line>}
      {source?.kind === "demo" && (
        <div
          role="status"
          className="flex flex-col items-start gap-2 rounded-lg border px-3 py-2.5"
        >
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              // The slots must show their empty state before focus moves, or it lands on a demo
              // card that is about to go, and falls to the page.
              flushSync(() => {
                for (const quantity of demo) {
                  removeData(quantity);
                }
              });
              // The button goes away with the demo, so focus moves on to the first slot's control.
              document
                .querySelector<HTMLElement>(
                  "[data-file-slot] input, [data-file-slot] button",
                )
                ?.focus();
            }}
          >
            {text.demoClear}
          </Button>
        </div>
      )}
    </div>
  );
}
