import { Check } from "lucide-react";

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

/** Verspätung als Feld: +59 min – Farbe nach Schwere, ab 60 min kräftig */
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
        "inline-flex h-8 min-w-[4.5rem] shrink-0 items-center justify-center gap-1 rounded-lg px-2 tabular-nums",
        s.cls,
        className,
      )}
      title={`${minutes} Minuten verspätet`}
    >
      <span className="text-base font-bold">+{minutes}</span>
      <span className="text-xs font-medium opacity-80">min</span>
    </span>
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
      {from}{" "}
      <span className="font-normal text-muted-foreground">
        {both ? "⇄" : "→"}
      </span>{" "}
      {to}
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
