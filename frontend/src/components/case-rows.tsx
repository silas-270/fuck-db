import { Check, X } from "lucide-react";

import { hm, serviceDate } from "@/lib/format";
import type { DelayCase } from "@/lib/types";
import { cn } from "@/lib/utils";
import { BoardRow } from "@/components/board";
import { DelayTile, LineBadge, Route } from "@/components/bits";
import { Button } from "@/components/ui/button";

/** Linke Spalte: Abfahrt groß, Tag darunter */
export function DepartureCell({
  dep,
  day,
}: {
  dep: string | null;
  day: string;
}) {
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

/** Rechte Spalte der Prüfliste: Verspätung, dazu ✗ und ✓. Beide Antworten sind gleich gut, darum ist keine gelb. */
export function Decide({
  children,
  leaving,
  onDecide,
  pending,
  className,
}: {
  children: React.ReactNode;
  leaving: boolean;
  /** noch nichts zu entscheiden: steht statt der Knöpfe in deren Spalte */
  pending?: string;
  className?: string;
  onDecide: (a: "accept" | "reject") => void;
}) {
  return (
    <div
      className={cn(
        "flex shrink-0 flex-col items-end gap-1.5 sm:flex-row sm:items-center sm:gap-5",
        className,
      )}
    >
      {children}
      {pending ? (
        <span className="w-19.5 text-center text-sm text-muted-foreground sm:w-22">
          {pending}
        </span>
      ) : (
        <div className="flex gap-1.5 sm:gap-2">
          <Button
            variant="ghost"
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
            variant="ghost"
            size="icon-row"
            className="text-success hover:text-success"
            onClick={() => onDecide("accept")}
            disabled={leaving}
            title="Mitgefahren"
            aria-label="Mitgefahren"
          >
            <Check strokeWidth={3} />
          </Button>
        </div>
      )}
    </div>
  );
}

/** Verspätung zum Prüfen: war ich dabei? */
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
        <div className="flex">
          <LineBadge name={c.line} />
        </div>
      </div>
      <Decide leaving={leaving} onDecide={onDecide}>
        <DelayTile minutes={c.arr_delay_min ?? 0} />
      </Decide>
    </BoardRow>
  );
}

/** Bestätigte Fahrt im Monat, rechts außen Platz für den Papierkorb */
export function MonthRow({
  c,
  children,
}: {
  c: DelayCase;
  children?: React.ReactNode;
}) {
  return (
    <BoardRow>
      <DepartureCell dep={c.planned_dep} day={c.service_date} />
      <div className="min-w-0 flex-1 space-y-1">
        <p className="text-pretty break-words">
          <Route from={c.from_name} to={c.to_name} />
        </p>
        <div className="flex">
          <LineBadge name={c.line} />
        </div>
      </div>
      <div className="flex shrink-0 items-center gap-1 sm:gap-3">
        <DelayTile minutes={c.arr_delay_min ?? 0} />
        {children}
      </div>
    </BoardRow>
  );
}
