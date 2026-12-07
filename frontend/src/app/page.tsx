"use client";

import * as React from "react";
import useSWR from "swr";
import { toast } from "sonner";
import { AlertTriangle, Check, CircleCheckBig, X } from "lucide-react";

import { api } from "@/lib/api";
import { dateTime, minutesSince, serviceDate } from "@/lib/format";
import type { DelayCase, Status } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState, PageHeader, useStatus } from "@/components/app-shell";
import { CoupledNote, DelayFigure, StopsTable, TimePair } from "@/components/case-parts";

export default function ReviewPage() {
  const { data: cases, error, isLoading, mutate } = useSWR<DelayCase[]>("/api/review", { refreshInterval: 30_000 });
  const { data: status, mutate: mutateStatus } = useStatus();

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
      toast.success(action === "accept" ? "In den Monatsspeicher gelegt" : "Verworfen", {
        description: `${c.line} ${c.train_number} · ${serviceDate(c.service_date)}`,
      });
    } catch (e) {
      toast.error("Hat nicht geklappt", { description: (e as Error).message });
    }
  }

  return (
    <>
      <PageHeader
        title="Erkannte Verspätungen"
        description="Bestätigen legt die Fahrt in den Monatsspeicher, Verwerfen löscht sie endgültig."
      />
      {status && <StatusBar status={status} />}
      {error ? (
        <EmptyState icon={<AlertTriangle />} title="Konnte nicht laden">
          {error.message}
        </EmptyState>
      ) : isLoading || !cases ? (
        <div className="grid gap-4">
          {[0, 1].map((i) => (
            <Skeleton key={i} className="h-44 rounded-xl" />
          ))}
        </div>
      ) : cases.length === 0 ? (
        <EmptyState icon={<CircleCheckBig />} title="Alles geprüft">
          Keine offenen Verspätungen.
        </EmptyState>
      ) : (
        <div className="grid gap-4">
          {cases.map((c) => (
            <CaseCard key={c.id} c={c} onDecide={(a) => decide(c, a)} />
          ))}
        </div>
      )}
    </>
  );
}

function StatusBar({ status }: { status: Status }) {
  const tick = status.heartbeat.tick?.last_ok_at;
  const src = status.heartbeat.source;
  const srcError = src?.last_error_at && (!src.last_ok_at || src.last_error_at > src.last_ok_at);
  const age = minutesSince(tick, status.now);
  const stale = age === null || age > 5;
  return (
    <div className="mb-6 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-muted-foreground">
      <span className="flex items-center gap-2">
        <span className={`size-2 rounded-full ${stale ? "bg-warning" : "bg-success"}`} />
        {stale ? "Takt hängt" : "Läuft"} · letzter Takt {dateTime(tick)}
      </span>
      <span>{status.watches} Strecken</span>
      <span>{status.open_runs} Fahrten unterwegs</span>
      <span>Stand {dateTime(status.now)}</span>
      {srcError && (
        <Badge variant="destructive" className="max-w-full truncate" title={src.last_error ?? ""}>
          Datenquelle: {src.last_error}
        </Badge>
      )}
    </div>
  );
}

function CaseCard({ c, onDecide }: { c: DelayCase; onDecide: (a: "accept" | "reject") => void }) {
  return (
    <Card className="gap-0 py-0 transition-shadow hover:shadow-sm">
      <div className="flex flex-col gap-5 p-5 sm:flex-row sm:items-start">
        <div className="min-w-0 flex-1 space-y-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="secondary" className="font-semibold">
                {c.line}
              </Badge>
              <span className="text-sm text-muted-foreground">Zug {c.train_number}</span>
              <span className="text-sm text-muted-foreground">· {serviceDate(c.service_date)}</span>
            </div>
            <h2 className="text-lg font-medium">
              {c.from_name} <span className="text-muted-foreground">→</span> {c.to_name}
            </h2>
            <p className="text-xs text-muted-foreground">
              Zuglauf {c.origin} → {c.destination}
            </p>
          </div>

          <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1.5 text-sm">
            <dt className="text-muted-foreground">Abfahrt</dt>
            <dd>
              <TimePair planned={c.planned_dep} actual={c.actual_dep} />
            </dd>
            <dt className="text-muted-foreground">Ankunft</dt>
            <dd>
              <TimePair planned={c.planned_arr} actual={c.actual_arr} delay={c.arr_delay_min} />
            </dd>
            {c.cause_codes.length > 0 && (
              <>
                <dt className="text-muted-foreground">Grund</dt>
                <dd>{c.cause_codes.join(", ")}</dd>
              </>
            )}
          </dl>
          <CoupledNote c={c} />
          <StopsTable c={c} />
        </div>

        <div className="flex items-center justify-between gap-4 sm:flex-col sm:items-end sm:justify-start">
          <div className="sm:text-right">
            <DelayFigure minutes={c.max_delay_min} className="sm:justify-end" />
            {c.max_delay_station && <p className="text-xs text-muted-foreground">max. in {c.max_delay_station}</p>}
          </div>
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => onDecide("reject")} aria-label="Verwerfen">
              <X /> Verwerfen
            </Button>
            <Button onClick={() => onDecide("accept")} aria-label="Bestätigen">
              <Check /> Bestätigen
            </Button>
          </div>
        </div>
      </div>
    </Card>
  );
}
