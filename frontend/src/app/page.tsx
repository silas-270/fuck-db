"use client";

import * as React from "react";
import useSWR from "swr";
import { toast } from "sonner";
import { AlertTriangle, Check, PartyPopper, X } from "lucide-react";

import { api } from "@/lib/api";
import { dateTime, hm, serviceDate } from "@/lib/format";
import type { DelayCase } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState, PageHeader, health, useStatus } from "@/components/app-shell";
import { DelayTile, LineBadge, Route } from "@/components/bits";

export default function ReviewPage() {
  const { data: cases, error, mutate } = useSWR<DelayCase[]>("/api/review", { refreshInterval: 30_000 });
  const { data: status, mutate: mutateStatus } = useStatus();
  const h = status && health(status);

  async function decide(c: DelayCase, action: "accept" | "reject") {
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
      toast.success(action === "accept" ? "Für den Antrag vorgemerkt" : "Verworfen");
    } catch (e) {
      toast.error("Hat nicht geklappt", { description: (e as Error).message });
    }
  }

  const n = cases?.length ?? 0;
  return (
    <>
      <PageHeader
        title="Prüfen"
        description={
          n > 0 ? `${n} ${n === 1 ? "Verspätung wartet" : "Verspätungen warten"} auf dich. Warst du im Zug?` : undefined
        }
      />

      {h && !h.ok && (
        <div className="mb-6 flex items-start gap-3 rounded-lg border border-sev-2/30 bg-sev-2/10 p-4 text-sm">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-sev-2" />
          <div>
            <p className="font-medium">{h.problem}</p>
            <p className="text-muted-foreground">
              Neue Verspätungen werden erst wieder erkannt, wenn das behoben ist
              {h.since && ` (zuletzt ok: ${dateTime(h.since)})`}.
            </p>
          </div>
        </div>
      )}

      {error ? (
        <EmptyState icon={<AlertTriangle />} title="Konnte nicht laden">
          {error.message}
        </EmptyState>
      ) : !cases ? (
        <div className="grid gap-3">
          {[0, 1].map((i) => (
            <Skeleton key={i} className="h-[88px] rounded-xl" />
          ))}
        </div>
      ) : n === 0 ? (
        <EmptyState icon={<PartyPopper />} title="Alles geprüft">
          Neue Verspätungen auf deinen Strecken tauchen hier automatisch auf.
        </EmptyState>
      ) : (
        <ul className="grid gap-3">
          {cases.map((c) => (
            <CaseRow key={c.id} c={c} onDecide={(a) => decide(c, a)} />
          ))}
        </ul>
      )}
    </>
  );
}

function CaseRow({ c, onDecide }: { c: DelayCase; onDecide: (a: "accept" | "reject") => void }) {
  return (
    <li className="flex items-center gap-4 rounded-xl border bg-background p-4 shadow-xs">
      <DelayTile minutes={c.max_delay_min} />
      <div className="min-w-0 flex-1 space-y-1">
        <p className="truncate font-medium">
          <Route from={c.from_name} to={c.to_name} />
        </p>
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-muted-foreground">
          <span>
            {serviceDate(c.service_date)}, {hm(c.planned_dep)}
          </span>
          <LineBadge name={c.line} />
        </p>
      </div>
      <div className="flex shrink-0 gap-2">
        <Button
          variant="outline"
          size="icon"
          className="rounded-full"
          onClick={() => onDecide("reject")}
          title="Verwerfen"
          aria-label="Verwerfen"
        >
          <X />
        </Button>
        <Button size="icon" className="rounded-full" onClick={() => onDecide("accept")} title="Bestätigen" aria-label="Bestätigen">
          <Check />
        </Button>
      </div>
    </li>
  );
}
