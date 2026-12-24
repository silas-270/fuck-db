"use client";

import * as React from "react";
import useSWR, { useSWRConfig } from "swr";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { toast } from "sonner";
import { X } from "lucide-react";

import { api } from "@/lib/api";
import { dayLabel, hm, today } from "@/lib/format";
import type { CheckedIn, Checkin } from "@/lib/types";
import { shortName } from "@/components/connection-list";
import { TripLine } from "@/components/live-trips";
import { QuestionCard } from "@/components/trip-questions";
import { Button } from "@/components/ui/button";

const KEY = "/api/checkins";
const city = (name: string) => shortName(name, []);

const failed = (e: unknown) =>
  toast.error("Hat nicht geklappt", { description: (e as Error).message });

function tell(r: { delay_min: number; counts: boolean }) {
  if (r.counts) toast.success(`+${r.delay_min} eingetragen`);
  else toast(`Nur ${r.delay_min} min zu spät, das zählt nicht`);
}

/** Alles neu laden, was an einer Fahrt hängt: sie selbst, Monat und Antrag */
function useRefresh() {
  const { mutate } = useSWRConfig();
  return React.useCallback(
    () =>
      mutate(
        (k) =>
          typeof k === "string" &&
          /^\/api\/(checkins|delays|claim|status|past|live)/.test(k),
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

/** Einchecken und zurück zur Startseite, wo die Fahrt dann läuft oder noch eine Frage hat. Eine vergangene
    Fahrt, bei der alles klar ist, steht gleich im Monat. */
export function useCheckIn() {
  const router = useRouter();
  const pathname = usePathname();
  const { busy, run } = useAction();
  const { mutate } = useSWRConfig();
  const checkIn = (trip: string, answers: Record<string, string> = {}) =>
    run(async () => {
      const { checkin: c, result } = await api<CheckedIn>(KEY, {
        method: "POST",
        body: JSON.stringify({ trip, answers }),
      });
      if (result) {
        tell(result);
        // In der Suche bleibt man: Vielleicht fehlt noch eine
        if (!pathname.startsWith("/suche")) router.push("/");
        return;
      }
      if (!c) return;
      // schon im Cache, bevor die Startseite aufgeht: sonst fehlt sie dort kurz
      await mutate<Checkin[]>(KEY, (old) => [...(old ?? []), c], {
        revalidate: false,
      });
      router.push("/");
      if (c.state === "active") toast.success("Eingecheckt");
    });
  return { checkIn, busy };
}

/** Laufende Fahrt und offene Fragen. Was am Ziel von selbst eingetragen wurde, wird hier einmal gemeldet. */
export function useCheckins() {
  const { data } = useSWR<Checkin[]>(KEY, { refreshInterval: 30_000 });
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
    running: data?.filter((c) => c.state === "active") ?? [],
    open: data?.filter((c) => c.state === "ask") ?? [],
  };
}

/** Laufende Fahrten unter der Auswahl, mit der erwarteten Verspätung. Zu tun gibt es nichts: Am Ziel
    werden sie eingetragen oder verschwinden. */
export function RunningTrips({ items }: { items: Checkin[] }) {
  if (!items.length) return null;
  return (
    <section className="pt-4">
      <h2 className="mb-3 text-lg font-semibold">Eingecheckt</h2>
      <ul className="grid gap-3 lg:grid-cols-2">
        {items.map((c) => (
          <li key={c.id} className="animate-flap rounded-xl bg-tafel pt-2">
            <div className="flex items-center justify-between pr-1.5 pl-4 text-sm font-medium text-tafel-foreground/70 sm:pl-5">
              nach {city(c.to.name)}
              <Discard c={c} />
            </div>
            <div className="-mt-1">
              <TripLine t={c.trip} />
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Discard({ c }: { c: Checkin }) {
  const { busy, run } = useAction();
  return (
    <button
      type="button"
      title="Doch nicht gefahren"
      aria-label={`Doch nicht nach ${city(c.to.name)} gefahren`}
      disabled={busy}
      onClick={() => run(() => api(`${KEY}/${c.id}`, { method: "DELETE" }))}
      className="flex size-10 items-center justify-center rounded-lg text-current outline-none hover:text-tafel-foreground focus-visible:ring-[3px] focus-visible:ring-ring disabled:opacity-50"
    >
      <X className="size-4" />
    </button>
  );
}

/** Am Ziel, aber unterwegs ging etwas schief: Für die Verspätung fehlt nur noch, womit man ankam */
export function ArrivalQuestions({ items }: { items: Checkin[] }) {
  return items.map((c) => <ArrivalQuestion key={c.id} c={c} />);
}

function ArrivalQuestion({ c }: { c: Checkin }) {
  const { busy, run } = useAction();
  const [picked, setPicked] = React.useState<string>();
  const day = c.trip.planned_dep.slice(0, 10);
  const pick = (arrival: string) => {
    setPicked(arrival);
    return run(async () => {
      const r = await api<{ delay_min: number; counts: boolean }>(
        `${KEY}/${c.id}/arrival`,
        { method: "POST", body: JSON.stringify({ arrival }) },
      );
      tell(r);
    });
  };
  return (
    <div className="mx-auto max-w-xl">
      <QuestionCard
        q={{
          id: String(c.id),
          text: `Mit welchem Zug warst du in ${city(c.to.name)}?`,
          note: `${day === today() ? "" : `${dayLabel(day, today())}, `}geplant ${hm(c.trip.planned_dep)} – ${hm(c.trip.planned_arr)}`,
          options: c.arrivals.map((a) => ({
            id: a.id,
            label: `an ${hm(a.actual_arr)}`,
            lines: a.lines,
          })),
        }}
        value={busy ? picked : undefined}
        disabled={busy}
        onPick={pick}
      >
        <div className="mt-2 -mb-2 flex flex-wrap justify-center gap-x-2">
          <Button asChild variant="ghost" className="text-muted-foreground">
            <Link href={`/eintragen/?checkin=${c.id}`}>Anders</Link>
          </Button>
          <Button
            variant="ghost"
            className="text-muted-foreground"
            disabled={busy}
            onClick={() =>
              run(() => api(`${KEY}/${c.id}`, { method: "DELETE" }))
            }
          >
            Doch nicht gefahren
          </Button>
        </div>
      </QuestionCard>
    </div>
  );
}
