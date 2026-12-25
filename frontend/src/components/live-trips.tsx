"use client";

import * as React from "react";
import useSWR from "swr";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ChevronLeft } from "lucide-react";

import { hm } from "@/lib/format";
import { cn } from "@/lib/utils";
import { lineColor } from "@/lib/look";
import type { LiveTrip, Routes, Station } from "@/lib/types";
import { ErrorNotice } from "@/components/board";
import { useCheckIn } from "@/components/checkins";
import { connections, shortName } from "@/components/connection-list";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

export function BackTitle({
  href,
  children,
}: {
  href: string;
  children: React.ReactNode;
}) {
  return (
    <div className="mt-1 mb-6 flex items-center gap-1 sm:mb-8">
      <Link
        href={href}
        aria-label="Zurück"
        className="-ml-2.5 flex size-10 shrink-0 items-center justify-center rounded-lg text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring"
      >
        <ChevronLeft className="size-7" />
      </Link>
      <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">
        {children}
      </h1>
    </div>
  );
}

/** Welche Verbindung man gerade fährt: erst hin, dann zurück */
export function LiveTrips({ from, to }: { from: string; to: string }) {
  const { data, error, mutate } = useSWR<Routes>("/api/routes");
  const all = connections(data?.routes ?? []);
  const names = all.flatMap((c) => [c.from.name, c.to.name]);
  const c = all.find((x) => x.from.eva === from && x.to.eva === to);

  return (
    <section className="sm:pt-4">
      <BackTitle href="/">Welcher Zug?</BackTitle>
      {error && !data ? (
        <ul className="rounded-xl bg-card">
          <ErrorNotice error={error} onRetry={() => mutate()} />
        </ul>
      ) : !data ? (
        <Loading />
      ) : !c ? (
        <p className="text-muted-foreground">Diese Verbindung gibt es nicht mehr.</p>
      ) : (
        <div className="grid items-start gap-8 lg:grid-cols-2">
          <Direction from={c.from} to={c.to} name={shortName(c.to.name, names)} />
          {c.both && (
            <Direction from={c.to} to={c.from} name={shortName(c.from.name, names)} />
          )}
          <Button asChild variant="outline" className="w-full sm:w-auto lg:justify-self-start">
            <Link href={`/suche/?from=${c.from.eva}&to=${c.to.eva}`}>
              Frühere Fahrt suchen
            </Link>
          </Button>
        </div>
      )}
    </section>
  );
}

function Direction({
  from,
  to,
  name,
}: {
  from: Station;
  to: Station;
  name: string;
}) {
  const router = useRouter();
  const { checkIn, busy } = useCheckIn();
  const { data, error, mutate } = useSWR<LiveTrip[]>(
    `/api/live?from=${from.eva}&to=${to.eva}`,
    { refreshInterval: 30_000 },
  );
  const [more, setMore] = React.useState(false);
  // Zuletzt abgefahren zuerst: Eingecheckt wird meist kurz nach dem Einsteigen
  const all = data?.toReversed() ?? [];
  const main = all.filter((t) => !t.minor);
  const rest = all.length - main.length;
  return (
    <div>
      <h2 className="mb-3 text-lg font-semibold">
        <span className="text-muted-foreground">nach</span> {name}
      </h2>
      {error && !data ? (
        <ul className="rounded-xl bg-card">
          <ErrorNotice error={error} onRetry={() => mutate()} />
        </ul>
      ) : !data ? (
        <Loading />
      ) : data.length === 0 ? (
        <p className="text-sm text-muted-foreground">Gerade keiner unterwegs</p>
      ) : (
        <ul className="space-y-2.5">
          {(more ? all : main).map((t, i) => (
            <li
              key={t.id}
              className="animate-flap"
              style={{ animationDelay: `${i * 50}ms`, animationFillMode: "backwards" }}
            >
              <TripRow
                t={t}
                disabled={busy}
                onClick={() =>
                  t.ask
                    ? router.push(`/unterwegs/fahrt/?id=${t.id}`)
                    : checkIn(t.id)
                }
              />
            </li>
          ))}
          {rest > 0 && !more && (
            <li>
              <Button
                variant="ghost"
                className="w-full text-muted-foreground"
                onClick={() => setMore(true)}
              >
                Nicht dabei? {rest} weitere
              </Button>
            </li>
          )}
        </ul>
      )}
    </div>
  );
}

const COUNTS = 20; // ab so vielen Minuten am Ziel zählt die Fahrt (claim.py: MIN_CASE_MIN)

function TripRow({
  t,
  disabled,
  onClick,
}: {
  t: LiveTrip;
  disabled: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className="block w-full rounded-xl bg-tafel text-left outline-none transition hover:bg-[oklch(from_var(--tafel)_calc(l+0.04)_calc(c+0.01)_h)] focus-visible:ring-[3px] focus-visible:ring-ring active:scale-[0.98]"
    >
      <TripLine t={t} />
    </button>
  );
}

/** Abfahrt, Strecke, Ankunft. Die Schilder sitzen auf der Strecke dort, wo man gerade ungefähr ist. */
export function TripLine({ t }: { t: LiveTrip }) {
  const at = `${t.progress * 100}%`;
  const late = t.delay_min ?? 0;
  return (
    <span className="flex h-16 items-center gap-3 px-4 text-lg font-semibold text-tafel-foreground tabular-nums sm:gap-4 sm:px-5">
      <span>{hm(t.planned_dep)}</span>
      <span className="relative h-7 flex-1">
        <span className="absolute inset-x-0 top-1/2 h-0.5 -translate-y-1/2 rounded-full bg-tafel-foreground/20" />
        <span
          className="absolute top-1/2 left-0 h-0.5 -translate-y-1/2 rounded-full bg-gelb"
          style={{ width: at }}
        />
        {/* um den eigenen Anteil zurück: bleibt an beiden Enden auf der Strecke */}
        <span
          className="absolute top-0 flex h-7 gap-1"
          style={{ left: at, transform: `translateX(-${at})` }}
        >
          {t.trains.map((x, i) => (
            <span
              key={i}
              className={cn(
                "flex items-center rounded-md px-1.5 text-xs text-white sm:px-2 sm:text-sm",
                x.cancelled && "line-through decoration-2",
              )}
              style={{
                backgroundColor: x.cancelled
                  ? "oklch(0.42 0.03 262)"
                  : lineColor(x.line),
              }}
            >
              {x.line.replace(/\s+/g, "")}
              {x.cancelled && <span className="sr-only"> fällt aus</span>}
            </span>
          ))}
        </span>
      </span>
      {/* feste Breite: so sind alle Strecken gleich lang */}
      <span className="flex w-[6.25rem] gap-1.5">
        {hm(t.planned_arr)}
        {late > 0 && (
          <span
            className={late >= COUNTS ? "text-gelb" : "text-tafel-foreground/60"}
          >
            +{late}
          </span>
        )}
      </span>
    </span>
  );
}

export function Loading() {
  return (
    <div className="space-y-2.5" aria-busy>
      <Skeleton className="h-16 rounded-xl" />
      <Skeleton className="h-16 rounded-xl" />
      <Skeleton className="h-16 rounded-xl" />
    </div>
  );
}
