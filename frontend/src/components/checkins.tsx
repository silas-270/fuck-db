"use client";

import * as React from "react";
import useSWR, { useSWRConfig } from "swr";
import { useRouter } from "next/navigation";
import { toast } from "sonner";

import { api } from "@/lib/api";
import { hm } from "@/lib/format";
import type { Checkin } from "@/lib/types";
import { shortName } from "@/components/connection-list";
import { COUNTS, TripLine } from "@/components/live-trips";
import { QuestionCard } from "@/components/trip-questions";
import { Button } from "@/components/ui/button";

const KEY = "/api/checkins";
const city = (name: string) => shortName(name, []);

const failed = (e: unknown) =>
  toast.error("Hat nicht geklappt", { description: (e as Error).message });

/** Alles neu laden, was an einer Fahrt hängt: sie selbst, Monat und Antrag */
function useRefresh() {
  const { mutate } = useSWRConfig();
  return React.useCallback(
    () =>
      mutate(
        (k) =>
          typeof k === "string" &&
          /^\/api\/(checkins|delays|claim|status)/.test(k),
      ),
    [mutate],
  );
}

/** Eine Änderung nach der anderen; Fehler als Meldung */
function useAction() {
  const refresh = useRefresh();
  const [busy, setBusy] = React.useState(false);
  async function run(action: () => Promise<void>) {
    setBusy(true);
    try {
      await action();
      await refresh();
    } catch (e) {
      failed(e);
    } finally {
      setBusy(false);
    }
  }
  return { busy, run };
}

/** Einchecken und zurück zur Startseite, die dann die Fahrt zeigt */
export function useCheckIn() {
  const router = useRouter();
  const { busy, run } = useAction();
  const { mutate } = useSWRConfig();
  const checkIn = (trip: string, answers: Record<string, string> = {}) =>
    run(async () => {
      const c = await api<Checkin>(KEY, {
        method: "POST",
        body: JSON.stringify({ trip, answers }),
      });
      // schon im Cache, bevor die Startseite aufgeht: sonst blitzt dort kurz die Auswahl auf
      await mutate<Checkin[]>(
        KEY,
        (old) => [...(old ?? []).filter((x) => x.state !== "active"), c],
        { revalidate: false },
      );
      router.push("/");
    });
  return { checkIn, busy };
}

/** Laufende Fahrt und offene Fragen. Was am Ziel von selbst eingetragen wurde, wird hier einmal gemeldet. */
export function useCheckins() {
  const { data, error } = useSWR<Checkin[]>(KEY, { refreshInterval: 30_000 });
  const refresh = useRefresh();
  const told = React.useRef(new Set<number>());

  React.useEffect(() => {
    for (const c of data ?? []) {
      if (c.state !== "done" || told.current.has(c.id)) continue;
      told.current.add(c.id);
      toast.success(
        `+${c.trip.delay_min} nach ${city(c.to.name)} eingetragen`,
        {
          duration: 8000,
        },
      );
      api(`${KEY}/${c.id}`, { method: "DELETE" }).then(refresh, () => {});
    }
  }, [data, refresh]);

  return {
    loading: !data && !error,
    active: data?.find((c) => c.state === "active"),
    open: data?.filter((c) => c.state === "ask") ?? [],
  };
}

function Discard({ c }: { c: Checkin }) {
  const { busy, run } = useAction();
  return (
    <Button
      variant="ghost"
      className="text-muted-foreground"
      busy={busy}
      onClick={() => run(() => api(`${KEY}/${c.id}`, { method: "DELETE" }))}
    >
      Doch nicht gefahren
    </Button>
  );
}

/** Eingecheckt: ersetzt die Startseite, bis man am Ziel ist. Zu tun gibt es nichts. */
export function ActiveTrip({ c }: { c: Checkin }) {
  const counts = (c.trip.delay_min ?? 0) >= COUNTS;
  return (
    <section className="mx-auto max-w-xl sm:pt-4">
      <h1 className="mt-1 mb-6 text-3xl font-bold tracking-tight text-balance sm:mb-8 sm:text-4xl">
        Du bist eingecheckt
      </h1>
      <div className="animate-flap rounded-2xl bg-tafel pt-5 pb-3 text-tafel-foreground">
        <p className="px-4 text-[1.375rem] leading-tight font-semibold tracking-tight sm:px-5">
          <span className="text-tafel-foreground/60">nach</span>{" "}
          {city(c.to.name)}
        </p>
        <TripLine t={c.trip} />
        {counts && (
          <p className="px-4 pb-2 text-sm font-medium text-gelb sm:px-5">
            Zählt voraussichtlich
          </p>
        )}
      </div>
      <div className="mt-3 flex justify-center">
        <Discard c={c} />
      </div>
    </section>
  );
}

/** Am Ziel, aber unterwegs ging etwas schief: Für die Verspätung fehlt nur noch, womit man ankam */
export function ArrivalQuestions({ items }: { items: Checkin[] }) {
  return items.map((c) => <ArrivalQuestion key={c.id} c={c} />);
}

function ArrivalQuestion({ c }: { c: Checkin }) {
  const { busy, run } = useAction();
  const [picked, setPicked] = React.useState<string>();
  const pick = (arrival: string) => {
    setPicked(arrival);
    return run(async () => {
      const r = await api<{ delay_min: number; counts: boolean }>(
        `${KEY}/${c.id}/arrival`,
        { method: "POST", body: JSON.stringify({ arrival }) },
      );
      if (r.counts)
        toast.success(`+${r.delay_min} nach ${city(c.to.name)} eingetragen`);
      else toast(`Nur ${r.delay_min} min zu spät, das zählt nicht`);
    });
  };
  return (
    <div className="mx-auto max-w-xl">
      <QuestionCard
        q={{
          id: String(c.id),
          text: `Mit welchem Zug warst du in ${city(c.to.name)}?`,
          note: `Geplant ${hm(c.trip.planned_dep)} – ${hm(c.trip.planned_arr)}`,
          options: c.arrivals.map((a) => ({
            id: a.id,
            label: `an ${hm(a.actual_arr)}`,
            lines: [a.line],
          })),
        }}
        value={busy ? picked : undefined}
        disabled={busy}
        onPick={pick}
      >
        <div className="mt-2 -mb-2 flex justify-center">
          <Discard c={c} />
        </div>
      </QuestionCard>
    </div>
  );
}
