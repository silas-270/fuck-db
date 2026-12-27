import { ArrowRight } from "lucide-react";

import { cn } from "@/lib/utils";

/** Verbindung auf der Startseite als Fahrkarte: oben das eine Ende, unten das andere, dazwischen die Perforation.
    Nur hier: Überall sonst wäre es Verkleidung. */
export function ConnectionTicket({
  from,
  to,
  both,
  onClick,
}: {
  from: string;
  to: string;
  both: boolean;
  onClick: () => void;
}) {
  const half =
    "flex min-h-15 flex-1 items-center gap-3 px-5 py-3 text-[1.375rem] leading-tight font-semibold tracking-tight sm:min-h-16";
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={`${from} ${both ? "und" : "nach"} ${to}`}
      className="on-tafel flex h-full w-full flex-col overflow-hidden rounded-2xl text-left outline-none transition hover:brightness-115 focus-visible:focus-ring focus-visible:-outline-offset-4 active:scale-[0.98]"
    >
      <span className={cn(half, "cut-b bg-tafel-hi")}>
        <span className="min-w-0 break-words">{from}</span>
      </span>
      <span className={cn(half, "cut-t bg-tafel")}>
        <span className="min-w-0 flex-1 break-words">{to}</span>
        {!both && (
          <ArrowRight className="size-5 shrink-0 text-gelb" aria-hidden />
        )}
      </span>
    </button>
  );
}
