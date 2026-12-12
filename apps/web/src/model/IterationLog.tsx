import { useState } from "react";

import type { FitModeDescription } from "@/model/selection";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Subscripted } from "@/lib/subscripts";
import { logRows, seconds, shortNumber } from "@/model/iterationTrace";
import type { IterationPoint } from "@/session/store";
import { STRINGS } from "@/strings";

const { iterationLog: text } = STRINGS.fit;
const units: Record<string, string> = STRINGS.fit.valueUnits;

function signed(value: number, digits: number): string {
  return `${value > 0 ? "+" : value < 0 ? "−" : ""}${shortNumber(Math.abs(value), digits)}`;
}

/**
 * The engine's iterations, newest first, folded until opened. Nothing for a fit that sent none.
 * Its rows are drawn only while it is open: a fit can send thousands, many each second.
 */
export function IterationLog({
  trace,
  mode,
}: {
  trace: readonly IterationPoint[];
  mode: FitModeDescription | undefined;
}) {
  const [open, setOpen] = useState(false);
  if (trace.length === 0) {
    return null;
  }
  const rows = open ? logRows(trace, mode) : [];
  return (
    <details
      className="mt-3 text-xs"
      data-testid="iteration-log"
      open={open}
      onToggle={(event) => {
        setOpen(event.currentTarget.open);
      }}
    >
      <summary className="cursor-pointer font-medium text-foreground">
        {text.title(trace.length)}
      </summary>
      <p className="mt-2 mb-0 text-muted-foreground">{text.note}</p>
      {/* Focusable, so that a keyboard can scroll it, also sideways on a phone. */}
      <div
        className="mt-2 max-h-72 overflow-auto"
        tabIndex={0}
        role="region"
        aria-label={text.title(trace.length)}
      >
        <Table aria-label={text.title(trace.length)}>
          <TableHeader>
            <TableRow>
              <TableHead>{text.columns.iteration}</TableHead>
              <TableHead className="text-right">{text.columns.chi2}</TableHead>
              <TableHead className="text-right">{text.columns.delta}</TableHead>
              <TableHead className="text-right">{text.columns.time}</TableHead>
              <TableHead>{text.columns.moved}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((row) => (
              <TableRow key={`${String(row.iteration)}:${row.begins ?? ""}`}>
                <TableCell className="font-mono tabular-nums">
                  {row.iteration}
                </TableCell>
                <TableCell className="text-right font-mono tabular-nums">
                  {shortNumber(row.chi2, 6)}
                </TableCell>
                <TableCell className="text-right font-mono tabular-nums">
                  {row.delta === null ? "–" : signed(row.delta, 3)}
                </TableCell>
                <TableCell className="text-right font-mono tabular-nums">
                  {seconds(row.elapsedS)}
                </TableCell>
                <TableCell>
                  {row.moved !== null && (
                    <Subscripted
                      text={[
                        row.moved.symbol,
                        signed(row.moved.change, 2),
                        units[row.moved.unit],
                      ]
                        .filter((part) => part !== undefined)
                        .join(" ")}
                    />
                  )}
                  {row.begins !== null && (
                    <span className="text-muted-foreground">
                      {`${row.moved === null ? "" : " · "}${text.begins[row.begins]}`}
                    </span>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </details>
  );
}
