"use client";

import * as React from "react";
import { useSWRConfig } from "swr";
import { toast } from "sonner";
import { Sparkles } from "lucide-react";

import { api } from "@/lib/api";
import { monthLabel } from "@/lib/format";
import type { Journey } from "@/lib/types";
import { useMonth } from "@/lib/use-month";
import { JourneyPreview } from "@/components/journey-rows";
import { Button } from "@/components/ui/button";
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
  }>();

  async function suggest() {
    setBusy(true);
    try {
      const journeys = await api<Journey[]>(
        `/api/review/recommend?month=${month}`,
      );
      setFound({ month, journeys });
      setOpen(true);
    } catch (e) {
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
        variant="ai"
        size="icon-sm"
        onClick={suggest}
        busy={busy}
        title="Fahrten vorschlagen"
        aria-label="Fahrten vorschlagen"
      >
        <Sparkles className="fill-current" />
      </Button>
      {found && (
        <SuggestionDialog
          {...found}
          open={open}
          onOpenChange={setOpen}
          onAccept={() => accept(found)}
        />
      )}
    </>
  );
}

/** Vorgeschlagene Reisen: alle übernehmen oder abbrechen. Ohne Vorschläge der Leerzustand. */
export function SuggestionDialog({
  month,
  journeys,
  open,
  onOpenChange,
  onAccept,
}: {
  month: string;
  journeys: Journey[];
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onAccept: () => Promise<unknown>;
}) {
  const [busy, setBusy] = React.useState(false);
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

  return (
    <Dialog open={open} onOpenChange={(o) => !busy && onOpenChange(o)}>
      {/* Kopf und Knöpfe bleiben stehen, nur die Liste scrollt */}
      <DialogContent
        className="grid-rows-[auto_minmax(0,1fr)_auto] overflow-hidden"
        aria-describedby={undefined}
      >
        <DialogHeader className="pr-10">
          <DialogTitle>Bist du so gefahren?</DialogTitle>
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
