import { useState } from "react";

import type { FitModeDescription } from "@shared/api";
import { Subscripted } from "@shared/lib/subscripts";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@shared/ui/table";

import { SESSION_STRINGS } from "../config/strings";
import { logRows, seconds, shortNumber } from "../lib/iteration-trace";
import type { IterationPoint } from "../model/store";

const { iterationLog: text } = SESSION_STRINGS.fit;
const units: Record<string, string> = SESSION_STRINGS.fit.valueUnits;

function signed(value: number, digits: number): string {
  return `${value > 0 ? "+" : value < 0 ? "−" : ""}${shortNumber(Math.abs(value), digits)}`;
}

/** Rows are drawn only while it is open: a fit can send thousands, many each second. */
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
