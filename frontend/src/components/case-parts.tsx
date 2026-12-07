"use client";

import { ChevronDown, Link2 } from "lucide-react";

import { hm } from "@/lib/format";
import type { DelayCase, StopTime } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

/** Soll → Ist, Ist rot, wenn verspätet */
export function TimePair({ planned, actual, delay }: { planned: string | null; actual: string | null; delay?: number | null }) {
  const late = actual && planned && new Date(actual) > new Date(planned);
  return (
    <span className="inline-flex items-baseline gap-1.5 tabular-nums">
      <span className={cn(late && "text-muted-foreground line-through decoration-muted-foreground/50")}>{hm(planned)}</span>
      {actual && actual !== planned && <span className={cn(late ? "font-medium text-destructive" : "")}>{hm(actual)}</span>}
      {!!delay && <span className="text-xs text-destructive">+{delay}</span>}
    </span>
  );
}

export function DelayFigure({ minutes, className }: { minutes: number; className?: string }) {
  return (
    <div className={cn("flex items-baseline gap-1 text-destructive", className)}>
      <span className="text-3xl font-semibold tracking-tight tabular-nums">+{minutes}</span>
      <span className="text-sm font-medium">min</span>
    </div>
  );
}

export function CoupledNote({ c }: { c: DelayCase }) {
  if (!c.coupled?.length) return null;
  return (
    <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
      <Link2 className="mt-0.5 size-3.5 shrink-0" />
      <span>
        Flügelzug, auf deiner Strecke ein Zug: gekuppelt mit{" "}
        {c.coupled.map((p, i) => (
          <span key={i}>
            {i > 0 && ", "}
            {p.line} {p.train_number}
            {p.destination && ` → ${p.destination}`}
          </span>
        ))}
      </span>
    </p>
  );
}

function StopCell({ e }: { e: StopTime }) {
  if (!e) return <TableCell className="text-muted-foreground/40">·</TableCell>;
  if (e.cancelled)
    return (
      <TableCell>
        <Badge variant="destructive">fällt aus</Badge>
      </TableCell>
    );
  return (
    <TableCell>
      <span className="inline-flex items-center gap-2">
        <TimePair planned={e.planned} actual={e.actual} delay={e.delay_min} />
        {e.type !== "REAL" && (
          <Badge variant="warning" className="font-normal lowercase">
            {e.type}
          </Badge>
        )}
      </span>
    </TableCell>
  );
}

export function StopsTable({ c }: { c: DelayCase }) {
  return (
    <Collapsible>
      <CollapsibleTrigger className="group flex items-center gap-1 text-xs text-muted-foreground transition-colors hover:text-foreground">
        <ChevronDown className="size-3.5 transition-transform group-data-[state=open]:rotate-180" />
        {c.stops.length} Halte
      </CollapsibleTrigger>
      <CollapsibleContent className="mt-2 overflow-hidden rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow className="bg-muted/40 hover:bg-muted/40">
              <TableHead className="pl-3">Halt</TableHead>
              <TableHead>Ankunft</TableHead>
              <TableHead>Abfahrt</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {c.stops.map((s) => (
              <TableRow key={s.eva}>
                <TableCell className={cn("pl-3", s.name === c.max_delay_station && "font-medium")}>{s.name}</TableCell>
                <StopCell e={s.arr} />
                <StopCell e={s.dep} />
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CollapsibleContent>
    </Collapsible>
  );
}
