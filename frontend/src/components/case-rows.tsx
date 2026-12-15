import { AlertTriangle, Check, X } from "lucide-react";

import { hm, serviceDate } from "@/lib/format";
import type { DelayCase } from "@/lib/types";
import { cn } from "@/lib/utils";
import { BoardRow } from "@/components/board";
import { DelayTile, LineBadge, Route, Stamp } from "@/components/bits";
import { Button } from "@/components/ui/button";

/** Linke Spalte: Abfahrt groß, Tag darunter */
export function DepartureCell({ dep, day }: { dep: string | null; day: string }) {
  return (
    <div className="w-14 shrink-0 sm:w-20">
      <p className="text-lg leading-tight font-semibold tabular-nums">
        {hm(dep)}
      </p>
      <p className="text-xs whitespace-nowrap text-muted-foreground">
        {serviceDate(day)}
      </p>
    </div>
  );
}

/** Verspätung zum Prüfen: war ich dabei? Beide Antworten sind gleich gut, darum ist keine gelb. */
export function CaseRow({
  c,
  leaving = false,
  onDecide,
}: {
  c: DelayCase;
  leaving?: boolean;
  onDecide: (a: "accept" | "reject") => void;
}) {
  return (
    <BoardRow leaving={leaving}>
      <DepartureCell dep={c.planned_dep} day={c.service_date} />
      <div className="min-w-0 flex-1 space-y-1">
        <p className="text-pretty break-words">
          <Route from={c.from_name} to={c.to_name} />
        </p>
        <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
          <LineBadge name={c.line} />
          {c.exclusion_hints.length > 0 && (
            <span className="inline-flex items-center gap-0.5 text-xs text-sev-2 sm:gap-1">
              <AlertTriangle className="size-3 shrink-0 sm:size-3.5" />
              Fremdverschuldet
            </span>
          )}
        </div>
      </div>
      <div className="flex shrink-0 flex-col items-end gap-1.5 sm:flex-row sm:items-center sm:gap-5">
        <DelayTile minutes={c.arr_delay_min ?? 0} />
        <div className="flex gap-1 sm:gap-2">
          <Button
            variant="outline"
            size="icon-row"
            className="text-muted-foreground hover:text-destructive"
            onClick={() => onDecide("reject")}
            disabled={leaving}
            title="Nicht mitgefahren"
            aria-label="Nicht mitgefahren"
          >
            <X />
          </Button>
          <Button
            variant="outline"
            size="icon-row"
            className="text-success"
            onClick={() => onDecide("accept")}
            disabled={leaving}
            title="Mitgefahren"
            aria-label="Mitgefahren"
          >
            <Check strokeWidth={3} />
          </Button>
        </div>
      </div>
    </BoardRow>
  );
}

/** Bestätigte Fahrt im Monat */
export function MonthRow({
  c,
  skipped = false,
  stamp = false,
}: {
  c: Pick<
    DelayCase,
    "service_date" | "from_name" | "to_name" | "line" | "arr_delay_min"
  >;
  /** zählt nicht für den Antrag: zu wenig Verspätung oder derselbe Zug doppelt */
  skipped?: boolean;
  stamp?: boolean;
}) {
  const late = c.arr_delay_min ?? 0;
  return (
    <BoardRow>
      <div className="w-14 shrink-0 text-xs font-medium whitespace-nowrap text-muted-foreground tabular-nums sm:w-20 sm:text-sm">
        {serviceDate(c.service_date)}
      </div>
      <div className="min-w-0 flex-1 space-y-1">
        <p className="text-pretty break-words">
          <Route from={c.from_name} to={c.to_name} />
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <LineBadge name={c.line} />
          {stamp && <Stamp>beantragt</Stamp>}
          {skipped && (
            <span className="text-xs text-muted-foreground">
              zählt nicht, {late < 20 ? "unter 20 min" : "doppelt"}
            </span>
          )}
        </div>
      </div>
      <DelayTile minutes={late} className={cn(skipped && "opacity-40")} />
    </BoardRow>
  );
}
