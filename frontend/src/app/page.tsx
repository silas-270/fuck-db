"use client";

import * as React from "react";
import useSWR, { useSWRConfig } from "swr";
import { toast } from "sonner";
import { AlertTriangle, Check, X } from "lucide-react";

import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { dateTime, hm, monthLabel, serviceDate } from "@/lib/format";
import type { Chain, DelayCase } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { health, useStatus } from "@/components/app-shell";
import {
  Board,
  BoardRow,
  BoardSkeleton,
  Count,
  ErrorNotice,
} from "@/components/board";
import { DelayTile, LineBadge, Route } from "@/components/bits";
import { MonthBoard } from "@/components/month-board";
import { ClaimMeter, PendingClaim } from "@/components/claim-meter";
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
  const routes = useSWR<Chain[]>(mode === "routes" ? "/api/review/routes" : null, {
    refreshInterval: 30_000,
  });
  const { mutate: mutateKey } = useSWRConfig();
  const [leaving, setLeaving] = React.useState<Set<number>>(new Set());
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

  const n = cases?.length ?? 0;
  // Nur zeigen, wenn es etwas zu prüfen gibt; solange die Liste lädt, sagt der Status, ob etwas kommt
  const showReview = !!error || (cases ? n > 0 : (status?.review ?? 0) > 0);
  return (
    <div className="space-y-6">
      <h1 className="sr-only">Tafel</h1>

      {h && !h.ok && (
        <div
          role="alert"
          className="flex gap-3 rounded-xl border border-sev-2/30 bg-sev-2/8 px-5 py-4 text-sm"
        >
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-sev-2" />
          <div>
            <p className="font-semibold">Betriebsstörung: {h.problem}</p>
            <p className="text-muted-foreground">
              Neue Verspätungen werden erst wieder erkannt, wenn das behoben ist
              {h.since && ` (zuletzt ok: ${dateTime(h.since)})`}.
            </p>
          </div>
        </div>
      )}

      <React.Suspense fallback={null}>
        <ClaimMeter />
      </React.Suspense>

      <React.Suspense fallback={null}>
        <PendingClaim />
      </React.Suspense>

      <div
        className={cn(
          "grid items-start gap-6",
          showReview && "lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]",
        )}
      >
        {showReview && (
          <Board
            title={<>Zu prüfen {n > 0 && <Count n={n} />}</>}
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
              routes.error ? (
                <ErrorNotice error={routes.error} onRetry={() => routes.mutate()} />
              ) : !routes.data ? (
                <BoardSkeleton rows={Math.min(status?.review ?? 2, 4)} />
              ) : (
                routes.data.map((c) => <ChainRow key={c.id} c={c} />)
              )
            ) : error ? (
              <ErrorNotice error={error} onRetry={() => mutate()} />
            ) : !cases ? (
              <BoardSkeleton rows={Math.min(status?.review ?? 2, 4)} />
            ) : (
              cases.map((c) => (
                <CaseRow
                  key={c.id}
                  c={c}
                  leaving={leaving.has(c.id)}
                  onDecide={(a) => decide(c, a)}
                />
              ))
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

function CaseRow({
  c,
  leaving,
  onDecide,
}: {
  c: DelayCase;
  leaving: boolean;
  onDecide: (a: "accept" | "reject") => void;
}) {
  return (
    <BoardRow leaving={leaving}>
      <div className="w-14 shrink-0 sm:w-20">
        <p className="text-lg leading-tight font-semibold tabular-nums">
          {hm(c.planned_dep)}
        </p>
        <p className="text-xs text-muted-foreground">
          {serviceDate(c.service_date)}
        </p>
      </div>
      <div className="min-w-0 flex-1 space-y-1">
        <p className="text-pretty break-words">
          <Route from={c.from_name} to={c.to_name} />
        </p>
        <LineBadge name={c.line} />
        {c.exclusion_hints.length > 0 && (
          <p className="flex items-start gap-1.5 text-xs text-sev-2">
            <AlertTriangle className="mt-px size-3.5 shrink-0" />
            <span>
              Gemeldet: {c.exclusion_hints.join(", ")}. Dafür zahlt die Bahn
              meist nicht.
            </span>
          </p>
        )}
      </div>
      <DelayTile
        minutes={c.arr_delay_min ?? 0}
        className="hidden sm:inline-flex"
      />
      <div className="flex shrink-0 flex-col items-end gap-1.5 sm:flex-row sm:items-center sm:gap-2">
        <DelayTile minutes={c.arr_delay_min ?? 0} className="sm:hidden" />
        <div className="flex gap-1.5 sm:gap-2">
          <Button
            variant="outline"
            size="icon"
            className="size-9 hover:border-destructive/40 hover:bg-destructive/8 hover:text-destructive sm:size-10"
            onClick={() => onDecide("reject")}
            disabled={leaving}
            title="Verwerfen"
            aria-label="Verwerfen"
          >
            <X />
          </Button>
          <Button
            size="icon"
            className="size-9 sm:size-10"
            onClick={() => onDecide("accept")}
            disabled={leaving}
            title="Mitgefahren: in den Antrag"
            aria-label="Mitgefahren: in den Antrag"
          >
            <Check strokeWidth={2.5} />
          </Button>
        </div>
      </div>
    </BoardRow>
  );
}
