"use client";

import * as React from "react";
import { flushSync } from "react-dom";
import { Megaphone, RotateCw } from "lucide-react";

import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

/** Eine Tafel: Kopfzeile mit Titel und höchstens einer Aktion, darunter Zeilen mit feinen Trennlinien. Überall dieselbe Form. */
export function Board({
  title,
  aside,
  children,
  className,
  busy,
}: {
  title: React.ReactNode;
  aside?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  busy?: boolean;
}) {
  return (
    <section
      className={cn(
        "scroll-mt-20 overflow-hidden rounded-xl border bg-card", // Platz für die feste Kopfleiste
        className,
      )}
    >
      <header className="flex min-h-14 items-center justify-between gap-3 border-b px-4 py-1.5 sm:px-5">
        <h2 className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 font-semibold">
          {title}
        </h2>
        {aside}
      </header>
      <ul
        aria-busy={busy || undefined}
        className={cn(
          "divide-y divide-rule transition-opacity",
          busy && "pointer-events-none opacity-50",
        )}
      >
        {children}
      </ul>
    </section>
  );
}

export function BoardRow({
  children,
  leaving,
  className,
}: {
  children: React.ReactNode;
  leaving?: boolean;
  className?: string;
}) {
  return (
    <li
      className={cn(
        "flex animate-in items-center gap-3 px-4 py-4 duration-200 fade-in-0 slide-in-from-left-1 sm:gap-5 sm:px-5",
        leaving && "animate-row-out",
        className,
      )}
    >
      {children}
    </li>
  );
}

const FIRST = 6; // etwa eine Handyhöhe
const MORE = 20;

/** Lange Liste: erst wenige Zeilen, darunter „Mehr ansehen“; „Weniger zeigen“ klappt in einem Schritt wieder ganz ein.
    Verschwindet eine Zeile, rückt die nächste nach. Für eine andere Liste (Monat) einen neuen key geben.
    `rest`: Nachrangiges, erst wenn alles andere zu sehen ist, auf Klick auf `restLabel`. */
export function LongList<T>({
  items: main,
  rest = [],
  restLabel,
  children,
}: {
  items: T[];
  rest?: T[];
  restLabel?: (n: number) => string;
  children: (item: T) => React.ReactNode;
}) {
  const [shown, setShown] = React.useState(FIRST);
  const [withRest, setWithRest] = React.useState(false);
  const footer = React.useRef<HTMLLIElement>(null);
  const items = withRest ? [...main, ...rest] : main;
  const more = items.length > shown;
  const offerRest = !more && !withRest && rest.length > 0;
  const less = withRest || (shown > FIRST && items.length > FIRST);

  function collapse() {
    const board = footer.current?.closest("section");
    flushSync(() => {
      setShown(FIRST);
      setWithRest(false);
    });
    // Der Knopf lag weit unten: zurück zum Anfang der Tafel, falls der nicht mehr zu sehen ist
    if (board && board.getBoundingClientRect().top < 0) board.scrollIntoView();
  }

  const button = "h-12 flex-1 rounded-none text-muted-foreground";
  return (
    <>
      {items.slice(0, shown).map(children)}
      {(more || less || offerRest) && (
        <li ref={footer} className="flex divide-x divide-rule">
          {less && (
            <Button variant="ghost" className={button} onClick={collapse}>
              Weniger zeigen
            </Button>
          )}
          {more && (
            <Button
              variant="ghost"
              className={button}
              onClick={() => setShown(shown + MORE)}
            >
              Mehr ansehen
            </Button>
          )}
          {offerRest && (
            <Button
              variant="ghost"
              className={button}
              onClick={() => {
                setWithRest(true);
                setShown(main.length + MORE);
              }}
            >
              {restLabel?.(rest.length) ?? "Mehr ansehen"}
            </Button>
          )}
        </li>
      )}
    </>
  );
}

/** Zeilen-Skeleton in der Form echter Zeilen (Zeit · Strecke+Linie · Feld), damit beim Laden nichts springt */
export function BoardSkeleton({
  rows = 3,
  tile = true,
}: {
  rows?: number;
  tile?: boolean;
}) {
  return (
    <>
      {Array.from({ length: rows }, (_, i) => (
        <li
          key={i}
          className="flex items-center gap-3 px-4 py-4 sm:gap-5 sm:px-5"
          aria-hidden
        >
          {tile && (
            <div className="w-14 shrink-0 space-y-1.5 sm:w-20">
              <Skeleton className="h-3.5 w-14" />
              <Skeleton className="h-5 w-12" />
            </div>
          )}
          <div className="min-w-0 flex-1 space-y-2">
            <Skeleton
              className="h-5"
              style={{ width: `${[62, 48, 55][i % 3]}%` }}
            />
            <Skeleton className="h-5 w-12" />
          </div>
          {tile && <Skeleton className="h-8 w-14 rounded-lg" />}
        </li>
      ))}
      <li className="sr-only">Lädt …</li>
    </>
  );
}

/** Durchsage statt Leerzustand mit Icon-Kreis */
export function Notice({
  title,
  children,
}: {
  title: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <li className="flex items-start gap-3 px-4 py-6 sm:px-5">
      <Megaphone className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
      <div className="space-y-0.5 text-sm">
        <p className="font-medium text-pretty">{title}</p>
        {children && (
          <div className="text-muted-foreground text-pretty">{children}</div>
        )}
      </div>
    </li>
  );
}

export function ErrorNotice({
  error,
  onRetry,
}: {
  error: Error;
  onRetry?: () => void;
}) {
  return (
    <li className="flex items-start gap-3 px-4 py-6 sm:px-5">
      <Megaphone className="mt-0.5 size-4 shrink-0 text-destructive" />
      <div className="min-w-0 flex-1 space-y-0.5 text-sm">
        <p className="font-medium text-pretty">
          Laden hat nicht geklappt
        </p>
        <p className="text-muted-foreground break-words">{error.message}</p>
      </div>
      {onRetry && (
        <Button variant="outline" size="sm" onClick={onRetry}>
          <RotateCw /> Neu laden
        </Button>
      )}
    </li>
  );
}

/** Zahl, die beim Wechsel wie ein Fallblatt hereinklappt */
export function Flip({
  value,
  className,
}: {
  value: React.ReactNode;
  className?: string;
}) {
  return (
    <span
      key={String(value)}
      className={cn("inline-block animate-flap tabular-nums", className)}
    >
      {value}
    </span>
  );
}

/** Anzahl im Tafelkopf: „· 12 Fahrten“. `wraps`: steht auf dem Handy in eigener Zeile, dort ohne Punkt */
export function Trips({ n, wraps }: { n: number; wraps?: boolean }) {
  return (
    <span className="font-normal whitespace-nowrap text-muted-foreground">
      <span className={cn(wraps && "max-sm:hidden")}>· </span>
      <Flip value={n} /> {n === 1 ? "Fahrt" : "Fahrten"}
    </span>
  );
}

/** Zählerschild in Gelb, z. B. Anzahl offener Fälle */
export function Count({ n, className }: { n: number; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-gelb px-1.5 text-xs leading-none font-bold text-gelb-foreground",
        className,
      )}
    >
      <Flip value={n} className="trim-caps" />
    </span>
  );
}
