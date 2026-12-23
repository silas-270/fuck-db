"use client";

import * as React from "react";
import useSWR, { useSWRConfig } from "swr";
import { toast } from "sonner";
import { AlertTriangle } from "lucide-react";

import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { dateTime, monthLabel } from "@/lib/format";
import type { Correction, Journey } from "@/lib/types";
import { health, useStatus } from "@/components/app-shell";
import { Board, BoardSkeleton, Trips, ErrorNotice } from "@/components/board";
import { Banner } from "@/components/banner";
import { MonthAi } from "@/components/month-ai";
import { MonthBoard } from "@/components/month-board";
import { ClaimSection } from "@/components/claim-meter";
import { EditJourney, type JourneyChoice } from "@/components/journey-edit";
import { JourneyList } from "@/components/journey-list";
import { CorrectionRow, JourneyRow } from "@/components/journey-rows";

const OUT_MS = 180; // so lange klappt eine Zeile weg

export default function BoardPage() {
  const {
    data: journeys,
    error,
    mutate,
  } = useSWR<Journey[]>("/api/review", { refreshInterval: 30_000 });
  const { data: corrections, mutate: mutateCorrections } = useSWR<Correction[]>(
    "/api/corrections",
    { revalidateOnFocus: false },
  );
  const { data: status, mutate: mutateStatus } = useStatus();
  const { mutate: mutateKey } = useSWRConfig();
  const [leaving, setLeaving] = React.useState<Set<string>>(new Set()); // gerade entschiedene Zeilen
  const h = status && health(status);

  /** Zeile ausblenden, speichern, alles neu laden, was davon abhängt */
  async function decide(
    j: Journey,
    save: () => Promise<unknown>,
    done: string,
  ) {
    setLeaving((s) => new Set(s).add(j.id));
    await new Promise((r) => setTimeout(r, OUT_MS));
    try {
      await save();
      const m = j.planned_dep.slice(0, 7);
      await Promise.all([
        mutate(), // was sich damit überschneidet, fliegt mit raus
        mutateCorrections(),
        mutateStatus(),
        mutateKey(`/api/delays?month=${m}`),
        mutateKey(`/api/claim?month=${m}`),
      ]);
      toast.success(done);
    } catch (e) {
      toast.error("Hat nicht geklappt", { description: (e as Error).message });
      mutate();
    } finally {
      setLeaving((s) => {
        const t = new Set(s);
        t.delete(j.id);
        return t;
      });
    }
  }

  const post = (path: string, body: object) => () =>
    api(path, { method: "POST", body: JSON.stringify(body) });
  const accept = (j: Journey, choice: JourneyChoice = { id: j.id }) =>
    decide(
      j,
      post("/api/review/accept", choice),
      `Vorgemerkt für ${monthLabel(j.planned_dep.slice(0, 7))}`,
    );

  const n = journeys?.length ?? 0;
  const likely = journeys?.filter((j) => !j.hint).length ?? 0;
  const fix = corrections?.length ?? 0;
  // Nur zeigen, wenn es etwas zu prüfen gibt; solange die Liste lädt, sagt der Status, ob etwas kommt
  const showList = !!error || (journeys ? n > 0 : (status?.review ?? 0) > 0);
  const showReview = showList || fix > 0;
  return (
    <div className="space-y-6">
      <h1 className="sr-only">Tafel</h1>

      {h && !h.ok && (
        <Banner
          tone="stoerung"
          icon={AlertTriangle}
          title={`Betriebsstörung: ${h.problem}`}
        >
          {h.since
            ? `Verspätungen fehlen seit ${dateTime(h.since)}`
            : "Neue Verspätungen fehlen"}
        </Banner>
      )}

      <React.Suspense fallback={null}>
        <ClaimSection />
      </React.Suspense>

      <div
        className={cn(
          "group/tafel grid items-start gap-6",
          // zwei Spalten nur, wenn es die Monatstafel gibt (leer lässt sie sich weg)
          showReview && "lg:has-[[data-month]]:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]",
        )}
      >
        {showReview && (
          <div className="space-y-6">
            {fix > 0 && (
              <Board title="Umstiege neu berechnet">
                <li className="px-4 py-3 text-sm text-muted-foreground sm:px-5">
                  Bei einer Reise mit Umstieg zählt nur die Ankunft am Ziel.
                  Diese Züge hast du früher einzeln bestätigt.
                </li>
                {corrections!.map((c) => (
                  <CorrectionRow
                    key={c.journey.id}
                    c={c}
                    leaving={leaving.has(c.journey.id)}
                    onDecide={(a) =>
                      decide(
                        c.journey,
                        post("/api/corrections", {
                          id: c.journey.id,
                          accept: a === "accept",
                        }),
                        a === "accept" ? "Neu berechnet" : "Bleibt so",
                      )
                    }
                  />
                ))}
              </Board>
            )}
            {showList && (
              <Board
                title={
                  <>Zu prüfen {likely > 0 && <Trips n={likely} wraps />}</>
                }
                aside={
                  // sitzt sonst bei „Bestätigt“; die Tafel fehlt, solange der Monat leer ist
                  n > 0 && (
                    <div className="group-has-[[data-month]]/tafel:hidden">
                      <React.Suspense fallback={null}>
                        <MonthAi />
                      </React.Suspense>
                    </div>
                  )
                }
              >
                {error ? (
                  <ErrorNotice error={error} onRetry={() => mutate()} />
                ) : !journeys ? (
                  <BoardSkeleton rows={Math.min(status?.review ?? 2, 4)} />
                ) : (
                  <JourneyList journeys={journeys}>
                    {(j) => (
                      <JourneyRow
                        key={j.id}
                        j={j}
                        leaving={leaving.has(j.id)}
                        edit={
                          <EditJourney
                            j={j}
                            disabled={leaving.has(j.id)}
                            onAccept={(choice) => accept(j, choice)}
                          />
                        }
                        onDecide={(a) =>
                          a === "accept"
                            ? accept(j)
                            : decide(
                                j,
                                post("/api/review/reject", { id: j.id }),
                                "Verworfen",
                              )
                        }
                      />
                    )}
                  </JourneyList>
                )}
              </Board>
            )}
          </div>
        )}

        <React.Suspense
          fallback={
            <div data-month>
              <Board title="Bestätigt">
                <BoardSkeleton rows={2} />
              </Board>
            </div>
          }
        >
          <MonthBoard hideEmpty={showReview} />
        </React.Suspense>
      </div>
    </div>
  );
}
