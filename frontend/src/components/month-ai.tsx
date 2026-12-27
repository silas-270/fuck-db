"use client";

import * as React from "react";
import { useSWRConfig } from "swr";
import { toast } from "sonner";
import { Sparkles } from "lucide-react";

import { api } from "@/lib/api";
import { euro, monthLabel } from "@/lib/format";
import type { Claim, Journey } from "@/lib/types";
import { useMonth } from "@/lib/use-month";
import { JourneyPreview } from "@/components/journey-rows";
import { BoardSkeleton } from "@/components/board";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

const trips = (n: number) => `${n} ${n === 1 ? "Fahrt" : "Fahrten"}`;

/** KI-Knopf: lässt das Backend (smart/recommend.py) Reisen des angezeigten Monats aus der Prüfliste
    auswählen und zeigt sie zum Übernehmen */
export function MonthAi() {
  const { month } = useMonth();
  const { mutate } = useSWRConfig();
  const [busy, setBusy] = React.useState(false);
  const [open, setOpen] = React.useState(false);
  // Monat gehört zum Ergebnis; beides bleibt beim Schließen stehen, damit der Dialog nicht leer ausblendet
  const [found, setFound] = React.useState<{
    month: string;
    journeys: Journey[];
    claim: Claim;
  }>();

  async function suggest() {
    setFound(undefined);
    setBusy(true);
    setOpen(true);
    try {
      const [journeys, claim] = await Promise.all([
        api<Journey[]>(`/api/review/recommend?month=${month}`),
        api<Claim>(`/api/claim?month=${month}`),
      ]);
      setFound({ month, journeys, claim });
    } catch (e) {
      setOpen(false);
      toast.error("Hat nicht geklappt", { description: (e as Error).message });
    } finally {
      setBusy(false);
    }
  }

  async function accept({ month, journeys }: NonNullable<typeof found>) {
    try {
      await api("/api/review/accept-many", {
        method: "POST",
        body: JSON.stringify({ ids: journeys.map((j) => j.id) }),
      });
      setOpen(false);
      toast.success(`${trips(journeys.length)} übernommen`);
    } catch (e) {
      toast.error("Hat nicht geklappt", { description: (e as Error).message });
    }
    await Promise.all(
      [
        "/api/review",
        "/api/corrections",
        "/api/status",
        `/api/delays?month=${month}`,
        `/api/claim?month=${month}`,
      ].map((key) => mutate(key)),
    );
  }

  return (
    <>
      <Button
        variant="ghost"
        size="icon-sm"
        className="bg-card text-muted-foreground"
        onClick={suggest}
        title="Fahrten vorschlagen"
        aria-label="Fahrten vorschlagen"
      >
        <Sparkles className="fill-current" />
      </Button>
      <SuggestionDialog
        month={found?.month ?? month}
        journeys={found?.journeys}
        claim={found?.claim}
        loading={busy}
        open={open}
        onOpenChange={setOpen}
        onAccept={() => (found ? accept(found) : Promise.resolve())}
      />
    </>
  );
}

/** Vorgeschlagene Reisen: alle übernehmen oder abbrechen. Ohne Vorschläge der Leerzustand. */
export function SuggestionDialog({
  month,
  journeys,
  claim,
  loading = false,
  open,
  onOpenChange,
  onAccept,
}: {
  month: string;
  journeys?: Journey[];
  claim?: Claim;
  loading?: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onAccept: () => Promise<unknown>;
}) {
  const [busy, setBusy] = React.useState(false);

  if (loading || !journeys || !claim)
    return (
      <Dialog open={open} onOpenChange={(o) => !busy && onOpenChange(o)}>
        <DialogContent
          className="grid-rows-[auto_minmax(0,1fr)_auto] overflow-hidden"
          aria-describedby={undefined}
        >
          <DialogHeader>
            <DialogTitle className="pr-10">Bist du so gefahren?</DialogTitle>
            <div className="flex items-center gap-3">
              <Skeleton className="h-2 flex-1 rounded-full" />
              <Skeleton className="h-3.5 w-20 shrink-0" />
            </div>
          </DialogHeader>
          <ul className="divide-y divide-rule overflow-y-auto overscroll-contain rounded-xl border bg-card">
            <BoardSkeleton rows={3} />
          </ul>
          <DialogFooter>
            <DialogClose asChild>
              <Button variant="outline">Abbrechen</Button>
            </DialogClose>
            <Button disabled>Übernehmen</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    );

  const n = journeys.length;

  if (n === 0)
    return (
      <Dialog open={open} onOpenChange={onOpenChange}>
        <DialogContent className="sm:max-w-sm">
          <div className="flex flex-col items-center gap-5 pt-6 pb-2 text-center">
            <span className="flex size-14 items-center justify-center rounded-xl bg-tafel text-gelb">
              <Sparkles className="size-7 fill-current" />
            </span>
            <DialogHeader className="text-center">
              <DialogTitle>Keine Vorschläge</DialogTitle>
              <DialogDescription className="text-pretty">
                Für {monthLabel(month)} wurde nichts Passendes gefunden.
              </DialogDescription>
            </DialogHeader>
          </div>
          <DialogClose asChild>
            <Button variant="outline">Schließen</Button>
          </DialogClose>
        </DialogContent>
      </Dialog>
    );

  const afterMinutes =
    claim.total_min + journeys.reduce((sum, j) => sum + j.arr_delay_min, 0);
  const afterRaw =
    Math.floor(afterMinutes / claim.unit_min) * claim.rate_cents;
  const afterPayable = Math.min(afterRaw, claim.cap_cents);
  const progress =
    claim.cap_cents > 0
      ? Math.min(100, Math.max(0, (afterPayable / claim.cap_cents) * 100))
      : 0;

  return (
    <Dialog open={open} onOpenChange={(o) => !busy && onOpenChange(o)}>
      {/* Kopf und Knöpfe bleiben stehen, nur die Liste scrollt */}
      <DialogContent
        className="grid-rows-[auto_minmax(0,1fr)_auto] overflow-hidden"
        aria-describedby={undefined}
      >
        <DialogHeader>
          <DialogTitle className="pr-10">Bist du so gefahren?</DialogTitle>
          <div className="flex items-center gap-3">
            <div
              className="h-2 flex-1 overflow-hidden rounded-full bg-muted dark:bg-secondary"
              role="progressbar"
              aria-label="Fortschritt zum Monatsziel"
              aria-valuemin={0}
              aria-valuemax={claim.cap_cents}
              aria-valuenow={afterPayable}
            >
              <div
                className="h-full rounded-full bg-gelb transition-[width] duration-500 ease-out"
                style={{ width: `${progress}%` }}
              />
            </div>
            <span className="shrink-0 text-xs font-medium tabular-nums text-muted-foreground">
              {euro(afterPayable)} / {euro(claim.cap_cents)}
            </span>
          </div>
        </DialogHeader>
        <ul className="divide-y divide-rule overflow-y-auto overscroll-contain rounded-xl border bg-card">
          {journeys.map((j) => (
            <JourneyPreview key={j.id} j={j} />
          ))}
        </ul>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline" disabled={busy}>
              Abbrechen
            </Button>
          </DialogClose>
          <Button
            busy={busy}
            onClick={async () => {
              setBusy(true);
              await onAccept();
              setBusy(false);
            }}
          >
            Übernehmen
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
