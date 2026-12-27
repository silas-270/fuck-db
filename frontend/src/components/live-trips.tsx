"use client";

import * as React from "react";
import useSWR from "swr";
import Link from "next/link";
import { useRouter } from "next/navigation";

import type { LiveTrip, Routes, Station } from "@/lib/types";
import { SubTitle } from "@/components/app-shell";
import { ErrorNotice } from "@/components/board";
import { useCheckIn } from "@/components/checkins";
import { connections, shortName } from "@/components/connection-list";
import { TripTicket } from "@/components/ticket";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

/** Welche Verbindung man gerade fährt: erst hin, dann zurück */
export function LiveTrips({ from, to }: { from: string; to: string }) {
  const { data, error, mutate } = useSWR<Routes>("/api/routes");
  const all = connections(data?.routes ?? []);
  const names = all.flatMap((c) => [c.from.name, c.to.name]);
  const c = all.find((x) => x.from.eva === from && x.to.eva === to);

  return (
    <section className="sm:pt-4">
      <SubTitle href="/">Welcher Zug?</SubTitle>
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
          <Button asChild variant="secondary" className="w-full sm:w-auto lg:justify-self-start">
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
        <ul className="space-y-3">
          {(more ? all : main).map((t, i) => (
            <li
              key={t.id}
              className="animate-flap"
              style={{ animationDelay: `${i * 50}ms`, animationFillMode: "backwards" }}
            >
              <TripTicket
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

export function Loading() {
  return (
    <div className="space-y-3" aria-busy>
      <Skeleton className="h-20 rounded-2xl" />
      <Skeleton className="h-20 rounded-2xl" />
      <Skeleton className="h-20 rounded-2xl" />
    </div>
  );
}
