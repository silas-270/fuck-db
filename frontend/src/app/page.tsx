"use client";

import * as React from "react";
import useSWR, { useSWRConfig } from "swr";
import { toast } from "sonner";
import { AlertTriangle } from "lucide-react";

import { api } from "@/lib/api";
import { groupRoutes, hideRoute, ownCases, useRoutes } from "@/lib/use-routes";
import { cn } from "@/lib/utils";
import { dateTime, monthLabel } from "@/lib/format";
import type { Chain, DelayCase } from "@/lib/types";
import { health, useStatus } from "@/components/app-shell";
import {
  Board,
  BoardSkeleton,
  Trips,
  ErrorNotice,
  LongList,
  Notice,
} from "@/components/board";
import { Banner } from "@/components/banner";
import { CaseRow } from "@/components/case-rows";
import { MonthBoard } from "@/components/month-board";
import { ClaimSection } from "@/components/claim-meter";
import { ChainRow } from "@/components/route-chains";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";

type ReviewMode = "cases" | "routes";
const MODE_KEY = "tracker.reviewMode";

/** Einzeln (✓/✗ je Zug) oder smart (Routen mit Umstiegen); im Browser gemerkt */
const modeListeners = new Set<() => void>();
function useReviewMode(): [ReviewMode, (m: ReviewMode) => void] {
  const mode = React.useSyncExternalStore(
    (cb) => {
      modeListeners.add(cb);
      return () => modeListeners.delete(cb);
    },
    () => (localStorage.getItem(MODE_KEY) === "routes" ? "routes" : "cases"),
    () => "cases" as ReviewMode,
  );
  const set = React.useCallback((m: ReviewMode) => {
    localStorage.setItem(MODE_KEY, m);
    modeListeners.forEach((cb) => cb());
  }, []);
  return [mode, set];
}

const OUT_MS = 180; // so lange klappt eine Zeile weg

export default function BoardPage() {
  const {
    data: cases,
    error,
    mutate,
  } = useSWR<DelayCase[]>("/api/review", { refreshInterval: 30_000 });
  const { data: status, mutate: mutateStatus } = useStatus();
  const [mode, setMode] = useReviewMode();
  const { routes, ...chains } = useRoutes(mode === "routes");
  const { mutate: mutateKey } = useSWRConfig();
  // gerade entschiedene Zeilen: Fall-id (Zahl) oder Routen-id (Text)
  const [leaving, setLeaving] = React.useState<Set<number | string>>(new Set());
  const h = status && health(status);

  async function decide(c: DelayCase, action: "accept" | "reject") {
    setLeaving((s) => new Set(s).add(c.id));
    await new Promise((r) => setTimeout(r, OUT_MS));
    const rest = (cases ?? []).filter((x) => x.id !== c.id);
    try {
      await mutate(
        async () => {
          await api(`/api/review/${c.id}/${action}`, { method: "POST" });
          return rest;
        },
        { optimisticData: rest, rollbackOnError: true, revalidate: false },
      );
      mutateStatus();
      if (action === "accept") {
        const m = c.service_date.slice(0, 7);
        mutateKey(`/api/delays?month=${m}`);
        mutateKey(`/api/claim?month=${m}`);
        mutate(); // derselbe Zug auf einer anderen Strecke fliegt mit raus
        toast.success(`Vorgemerkt für ${monthLabel(m)}`);
      } else {
        toast("Verworfen");
      }
    } catch (e) {
      toast.error("Hat nicht geklappt", { description: (e as Error).message });
    } finally {
      setLeaving((s) => {
        const t = new Set(s);
        t.delete(c.id);
        return t;
      });
    }
  }

  /** Eine Route entscheiden: alle ihre verspäteten Züge auf einmal, jeder wird eine eigene Fahrt im Monat */
  async function decideRoute(c: Chain, action: "accept" | "reject") {
    const ids = action === "accept" ? c.case_ids : ownCases(c, routes ?? []);
    setLeaving((s) => new Set(s).add(c.id));
    await new Promise((r) => setTimeout(r, OUT_MS));
    try {
      const done =
        ids.length > 0
          ? await api<{ months: string[] } | undefined>(
              `/api/review/${action}`,
              {
                method: "POST",
                body: JSON.stringify({ case_ids: ids }),
              },
            )
          : undefined;
      if (ids.length < c.case_ids.length) hideRoute(c.id);
      await Promise.all([
        chains.mutate(),
        mutate(),
        mutateStatus(),
        ...[...new Set(done?.months)].flatMap((m) => [
          mutateKey(`/api/delays?month=${m}`),
          mutateKey(`/api/claim?month=${m}`),
        ]),
      ]);
      if (done) {
        const k = done.months.length;
        toast.success(
          `${k} ${k === 1 ? "Fahrt" : "Fahrten"} vorgemerkt für ${monthLabel(done.months[0])}`,
        );
      } else {
        toast("Verworfen");
      }
    } catch (e) {
      toast.error("Hat nicht geklappt", { description: (e as Error).message });
      chains.mutate();
    } finally {
      setLeaving((s) => {
        const t = new Set(s);
        t.delete(c.id);
        return t;
      });
    }
  }

  const n = cases?.length ?? 0;
  // Nur zeigen, wenn es etwas zu prüfen gibt; solange die Liste lädt, sagt der Status, ob etwas kommt
  const showReview = !!error || (cases ? n > 0 : (status?.review ?? 0) > 0);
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
          "grid items-start gap-6",
          showReview && "lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]",
        )}
      >
        {showReview && (
          <Board
            title={<>Zu prüfen {n > 0 && <Trips n={n} wraps />}</>}
            aside={
              <ToggleGroup
                type="single"
                value={mode}
                onValueChange={(v) => v && setMode(v as ReviewMode)}
                className="w-auto shrink-0"
              >
                <ToggleGroupItem value="cases" className="h-7 px-2.5 text-xs">
                  Einzeln
                </ToggleGroupItem>
                <ToggleGroupItem value="routes" className="h-7 px-2.5 text-xs">
                  Routen
                </ToggleGroupItem>
              </ToggleGroup>
            }
          >
            {mode === "routes" ? (
              chains.error ? (
                <ErrorNotice
                  error={chains.error}
                  onRetry={() => chains.mutate()}
                />
              ) : !routes ? (
                <BoardSkeleton rows={Math.min(status?.review ?? 2, 4)} />
              ) : routes.length === 0 ? (
                <Notice title="Keine vollständige Route">
                  Die Verspätungen stehen unter Einzeln.
                </Notice>
              ) : (
                <LongList key="routes" items={groupRoutes(routes)}>
                  {(g) => (
                    <ChainRow
                      key={g[0].id}
                      chains={g}
                      leaving={leaving}
                      onDecide={decideRoute}
                    />
                  )}
                </LongList>
              )
            ) : error ? (
              <ErrorNotice error={error} onRetry={() => mutate()} />
            ) : !cases ? (
              <BoardSkeleton rows={Math.min(status?.review ?? 2, 4)} />
            ) : (
              <LongList key="cases" items={cases}>
                {(c) => (
                  <CaseRow
                    key={c.id}
                    c={c}
                    leaving={leaving.has(c.id)}
                    onDecide={(a) => decide(c, a)}
                  />
                )}
              </LongList>
            )}
          </Board>
        )}

        <React.Suspense
          fallback={
            <Board title="Monat">
              <BoardSkeleton rows={2} />
            </Board>
          }
        >
          <MonthBoard />
        </React.Suspense>
      </div>
    </div>
  );
}
