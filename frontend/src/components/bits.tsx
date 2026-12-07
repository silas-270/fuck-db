import { lineColor, severity } from "@/lib/look";
import { cn } from "@/lib/utils";

export function LineBadge({ name, className }: { name: string; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex h-5 items-center rounded px-1.5 text-[11px] font-semibold tracking-wide text-white",
        className,
      )}
      style={{ backgroundColor: lineColor(name) }}
    >
      {name.replace(/\s+/g, "")}
    </span>
  );
}

/** Verspätung als farbiges Feld: +59 / min */
export function DelayTile({ minutes, className }: { minutes: number; className?: string }) {
  const s = severity(minutes);
  return (
    <div
      className={cn("flex size-12 shrink-0 flex-col items-center justify-center rounded-lg", s.bg, s.text, className)}
      title={`${minutes} Minuten verspätet`}
    >
      <span className="text-base leading-none font-semibold tabular-nums">+{minutes}</span>
      <span className="mt-0.5 text-[10px] font-medium opacity-80">min</span>
    </div>
  );
}

export function Route({ from, to, both = false }: { from: string; to: string; both?: boolean }) {
  return (
    <span>
      {from} <span className="text-muted-foreground">{both ? "⇄" : "→"}</span> {to}
    </span>
  );
}
