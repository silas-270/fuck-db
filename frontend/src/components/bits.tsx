import { ArrowLeftRight, ArrowRight, Check } from "lucide-react";

import { lineColor, severity } from "@/lib/look";
import { cn } from "@/lib/utils";

/** Linie als Schild in fester Netzplan-Farbe */
export function LineBadge({
  name,
  className,
}: {
  name: string;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex h-5 items-center rounded-md px-1.5 text-xs font-semibold text-white",
        className,
      )}
      style={{ backgroundColor: lineColor(name) }}
    >
      {name.replace(/\s+/g, "")}
    </span>
  );
}

/** Verspätung in Minuten als Feld: +59 – Farbe nach Schwere, ab 60 min kräftig */
export function DelayTile({
  minutes,
  className,
}: {
  minutes: number;
  className?: string;
}) {
  const s = severity(minutes);
  return (
    <span
      className={cn(
        "inline-flex h-8 min-w-14 shrink-0 items-center justify-center rounded-lg px-2 font-bold tabular-nums",
        s.cls,
        className,
      )}
      title={`${minutes} Minuten verspätet`}
    >
      <span className="trim-caps">+{minutes}</span>
    </span>
  );
}

/** Pfeil zwischen zwei Halten, so groß wie die Schrift und mittig zur Höhe der Großbuchstaben (Rubik: 0,7 em) */
export function RouteArrow({ both = false }: { both?: boolean }) {
  const Icon = both ? ArrowLeftRight : ArrowRight;
  return (
    <Icon
      role="img"
      aria-label={both ? "hin und zurück" : "nach"}
      className="inline size-[1em] align-[-0.15em] text-muted-foreground"
    />
  );
}

export function Route({
  from,
  to,
  both = false,
}: {
  from: string;
  to: string;
  both?: boolean;
}) {
  return (
    <span className="font-semibold">
      {from} <RouteArrow both={both} /> {to}
    </span>
  );
}

/** Markierung „beantragt“ */
export function Stamp({ children }: { children: React.ReactNode }) {
  return (
    <span className="inline-flex h-5 items-center gap-1 rounded-md bg-success/12 px-1.5 text-xs font-semibold text-success">
      <Check className="size-3" strokeWidth={3} />
      {children}
    </span>
  );
}
