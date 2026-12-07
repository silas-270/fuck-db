"use client";

import * as React from "react";
import { Megaphone, RotateCw } from "lucide-react";

import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

/** Eine Tafel: dunkelblaue Kopfzeile, darunter Zeilen mit feinen Trennlinien. Überall dieselbe Form. */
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
    <section className={cn("overflow-hidden rounded-sm border-[1.5px] border-tafel bg-card", className)}>
      <header className="flex min-h-11 items-center justify-between gap-3 bg-tafel px-4 text-tafel-foreground">
        <h2 className="flex items-center gap-2 caps text-sm">{title}</h2>
        {aside}
      </header>
      <ul
        aria-busy={busy || undefined}
        className={cn("divide-y divide-rule transition-opacity", busy && "pointer-events-none opacity-50")}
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
        "flex animate-in items-center gap-3 px-4 py-3 duration-200 fade-in-0 slide-in-from-left-1 hover:bg-accent/50 sm:gap-4",
        leaving && "animate-row-out",
        className,
      )}
    >
      {children}
    </li>
  );
}

/** Zeilen-Skeleton in der Form echter Zeilen (Zeit · Strecke+Linie · Feld), damit beim Laden nichts springt */
export function BoardSkeleton({ rows = 3, tile = true }: { rows?: number; tile?: boolean }) {
  return (
    <>
      {Array.from({ length: rows }, (_, i) => (
        <li key={i} className="flex items-center gap-3 px-4 py-3 sm:gap-4" aria-hidden>
          {tile && (
            <div className="w-16 shrink-0 space-y-1.5 sm:w-20">
              <Skeleton className="h-3 w-12" />
              <Skeleton className="h-5 w-11" />
            </div>
          )}
          <div className="min-w-0 flex-1 space-y-2">
            <Skeleton className="h-4.5" style={{ width: `${[62, 48, 55][i % 3]}%` }} />
            <Skeleton className="h-5 w-12" />
          </div>
          {tile && <Skeleton className="h-9 w-14" />}
        </li>
      ))}
      <li className="sr-only">Lädt …</li>
    </>
  );
}

/** Durchsage statt Leerzustand mit Icon-Kreis */
export function Notice({ title, children }: { title: React.ReactNode; children?: React.ReactNode }) {
  return (
    <li className="flex items-start gap-3 px-4 py-5">
      <Megaphone className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
      <div className="space-y-0.5 text-sm">
        <p className="font-medium text-pretty">{title}</p>
        {children && <div className="text-muted-foreground text-pretty">{children}</div>}
      </div>
    </li>
  );
}

export function ErrorNotice({ error, onRetry }: { error: Error; onRetry?: () => void }) {
  return (
    <li className="flex flex-wrap items-start gap-3 px-4 py-5">
      <Megaphone className="mt-0.5 size-4 shrink-0 text-destructive" />
      <div className="min-w-0 flex-1 space-y-0.5 text-sm">
        <p className="font-medium text-pretty">
          Wegen einer Störung im Betriebsablauf konnte nichts geladen werden.
        </p>
        <p className="text-muted-foreground break-words">{error.message}</p>
      </div>
      {onRetry && (
        <Button variant="outline" size="sm" onClick={onRetry}>
          <RotateCw /> Erneut versuchen
        </Button>
      )}
    </li>
  );
}

/** Zahl, die beim Wechsel wie ein Fallblatt hereinklappt */
export function Flip({ value, className }: { value: React.ReactNode; className?: string }) {
  return (
    <span key={String(value)} className={cn("inline-block animate-flap tabular-nums", className)}>
      {value}
    </span>
  );
}

/** Zählerschild in Gelb, z. B. Anzahl offener Fälle */
export function Count({ n, className }: { n: number; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex h-5 min-w-5 items-center justify-center rounded-sm bg-gelb px-1 font-display text-[13px] leading-none font-bold text-gelb-foreground",
        className,
      )}
    >
      <Flip value={n} />
    </span>
  );
}
