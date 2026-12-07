"use client";

import * as React from "react";
import useSWR from "swr";
import { toast } from "sonner";
import { AlertTriangle, ArrowLeftRight, ArrowRight, Loader2, Route, Trash2 } from "lucide-react";

import { api } from "@/lib/api";
import type { Watch } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState, PageHeader, useStatus } from "@/components/app-shell";
import { AddWatchDialog } from "@/components/add-watch-dialog";

export default function WatchesPage() {
  const { data: watches, error, isLoading, mutate } = useSWR<Watch[]>("/api/watches", { refreshInterval: 60_000 });
  const { mutate: mutateStatus } = useStatus();
  const refresh = () => {
    mutate();
    mutateStatus();
  };

  return (
    <>
      <PageHeader title="Überwachte Strecken" description="Rund um die Uhr, alle Nahverkehrszüge zwischen Einstieg und Ausstieg.">
        <AddWatchDialog onAdded={refresh} />
      </PageHeader>
      {error ? (
        <EmptyState icon={<AlertTriangle />} title="Konnte nicht laden">
          {error.message}
        </EmptyState>
      ) : isLoading || !watches ? (
        <div className="grid gap-3">
          {[0, 1].map((i) => (
            <Skeleton key={i} className="h-24 rounded-xl" />
          ))}
        </div>
      ) : watches.length === 0 ? (
        <EmptyState icon={<Route />} title="Noch keine Strecke">
          Mit „Strecke“ oben rechts die erste anlegen.
        </EmptyState>
      ) : (
        <div className="grid gap-3">
          {watches.map((w) => (
            <WatchRow key={w.id} w={w} onRemoved={refresh} />
          ))}
        </div>
      )}
    </>
  );
}

function WatchRow({ w, onRemoved }: { w: Watch; onRemoved: () => void }) {
  const Arrow = w.both ? ArrowLeftRight : ArrowRight;
  return (
    <Card className="flex-row items-center gap-4 px-5 py-4">
      <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground">
        <Arrow className="size-5" />
      </div>
      <div className="min-w-0 flex-1 space-y-1.5">
        <p className="font-medium">
          {w.from_name} <span className="text-muted-foreground">{w.both ? "⇄" : "→"}</span> {w.to_name}
        </p>
        <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
          {w.lines.map((l) => (
            <Badge key={l} variant="secondary">
              {l}
            </Badge>
          ))}
          <span className="ml-1">
            {w.stops} Halte · {w.both ? "beide Richtungen" : "nur Hinfahrt"}
          </span>
        </div>
      </div>
      <div className="hidden text-right sm:block">
        <p className="text-lg font-semibold tabular-nums">{w.open_runs}</p>
        <p className="text-xs text-muted-foreground">unterwegs</p>
      </div>
      <RemoveButton w={w} onRemoved={onRemoved} />
    </Card>
  );
}

function RemoveButton({ w, onRemoved }: { w: Watch; onRemoved: () => void }) {
  const [busy, setBusy] = React.useState(false);
  const [open, setOpen] = React.useState(false);
  async function remove() {
    setBusy(true);
    try {
      await api(`/api/watches/${w.id}`, { method: "DELETE" });
      toast.success("Strecke entfernt");
      setOpen(false);
      onRemoved();
    } catch (e) {
      toast.error("Nicht entfernt", { description: (e as Error).message });
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="ghost" size="icon" title="Entfernen" className="text-muted-foreground hover:text-destructive">
          <Trash2 />
          <span className="sr-only">Entfernen</span>
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Strecke entfernen?</DialogTitle>
          <DialogDescription>
            {w.from_name} {w.both ? "⇄" : "→"} {w.to_name} wird nicht mehr überwacht. Offene Fälle in der Prüfliste
            bleiben erhalten.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Abbrechen</Button>
          </DialogClose>
          <Button variant="destructive" onClick={remove} disabled={busy}>
            {busy && <Loader2 className="animate-spin" />}
            Entfernen
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
