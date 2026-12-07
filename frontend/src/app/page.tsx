"use client";

import * as React from "react";
import useSWR, { useSWRConfig } from "swr";
import { toast } from "sonner";
import { Check, X } from "lucide-react";

import { api } from "@/lib/api";
import { dateTime, hm, monthLabel, serviceDate } from "@/lib/format";
import type { DelayCase } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { health, useStatus } from "@/components/app-shell";
import { Board, BoardRow, BoardSkeleton, Count, ErrorNotice, Notice } from "@/components/board";
import { DelayTile, LineBadge, Route } from "@/components/bits";
import { MonthBoard } from "@/components/month-board";

const OUT_MS = 180; // so lange klappt eine Zeile weg

export default function BoardPage() {
  const { data: cases, error, mutate } = useSWR<DelayCase[]>("/api/review", { refreshInterval: 30_000 });
  const { data: status, mutate: mutateStatus } = useStatus();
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
  return (
    <div className="space-y-8 sm:space-y-10">
      <h1 className="sr-only">Tafel</h1>

      {h && !h.ok && (
        <div role="alert" className="overflow-hidden rounded-sm border-[1.5px] border-foreground bg-card">
          <div className="hazard h-2" />
          <div className="px-4 py-3 text-sm">
            <p className="font-semibold">Betriebsstörung: {h.problem}</p>
            <p className="text-muted-foreground">
              Neue Verspätungen werden erst wieder erkannt, wenn das behoben ist
              {h.since && ` (zuletzt ok: ${dateTime(h.since)})`}.
            </p>
          </div>
        </div>
      )}

      <Board title={<>Zu prüfen {n > 0 && <Count n={n} />}</>}>
        {error ? (
          <ErrorNotice error={error} onRetry={() => mutate()} />
        ) : !cases ? (
          <BoardSkeleton rows={2} />
        ) : n === 0 ? (
          <Notice title="Derzeit keine Verspätungen. Wir bitten um Entschuldigung.">
            Neue Fälle auf deinen Strecken tauchen hier von selbst auf.
          </Notice>
        ) : (
          cases.map((c) => (
            <CaseRow key={c.id} c={c} leaving={leaving.has(c.id)} onDecide={(a) => decide(c, a)} />
          ))
        )}
      </Board>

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
      <div className="w-16 shrink-0 sm:w-20">
        <p className="text-xs text-muted-foreground">{serviceDate(c.service_date)}</p>
        <p className="font-display text-xl leading-tight font-bold tabular-nums">{hm(c.planned_dep)}</p>
      </div>
      <div className="min-w-0 flex-1 space-y-1">
        <p className="text-pretty">
          <Route from={c.from_name} to={c.to_name} />
        </p>
        <LineBadge name={c.line} />
      </div>
      <DelayTile minutes={c.max_delay_min} className="hidden sm:inline-flex" />
      <div className="flex shrink-0 flex-col items-end gap-1.5 sm:flex-row sm:items-center sm:gap-2">
        <DelayTile minutes={c.max_delay_min} className="sm:hidden" />
        <div className="flex gap-1.5 sm:gap-2">
          <Button
            variant="outline"
            size="icon"
            className="hover:border-destructive hover:text-destructive"
            onClick={() => onDecide("reject")}
            disabled={leaving}
            title="Verwerfen"
            aria-label="Verwerfen"
          >
            <X />
          </Button>
          <Button size="icon" onClick={() => onDecide("accept")} disabled={leaving} title="Bestätigen" aria-label="Bestätigen">
            <Check strokeWidth={2.75} />
          </Button>
        </div>
      </div>
    </BoardRow>
  );
}
