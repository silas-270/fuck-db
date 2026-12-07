import { lineColor, severity } from "@/lib/look";
import { cn } from "@/lib/utils";

/** Linie als Schild in fester Netzplan-Farbe */
export function LineBadge({ name, className }: { name: string; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex h-5 items-center rounded-sm px-1.5 font-display text-[13px] leading-none font-bold tracking-wide text-white",
        className,
      )}
      style={{ backgroundColor: lineColor(name) }}
    >
      {name.replace(/\s+/g, "")}
    </span>
  );
}

/** Verspätung als Feld: +59 – Farbe nach Schwere, ab 60 min invertiert */
export function DelayTile({ minutes, className }: { minutes: number; className?: string }) {
  const s = severity(minutes);
  return (
    <span
      className={cn(
        "inline-flex h-9 min-w-14 shrink-0 items-baseline justify-center gap-0.5 rounded-sm border-[1.5px] px-1.5 pt-1.5 font-display tabular-nums",
        s.cls,
        className,
      )}
      title={`${minutes} Minuten verspätet`}
    >
      <span className="text-xl leading-none font-bold">+{minutes}</span>
      <span className="text-[11px] leading-none font-semibold opacity-80">min</span>
    </span>
  );
}

export function Route({ from, to, both = false }: { from: string; to: string; both?: boolean }) {
  return (
    <span className="font-display text-[17px] font-semibold">
      {from} <span className="font-sans text-muted-foreground">{both ? "⇄" : "→"}</span> {to}
    </span>
  );
}

/** Amtlicher Stempel, z. B. „beantragt“ */
export function Stamp({ children }: { children: React.ReactNode }) {
  return (
    <span className="inline-block -rotate-3 rounded-sm border-2 border-success px-1.5 py-0.5 caps text-success">
      {children}
    </span>
  );
}
