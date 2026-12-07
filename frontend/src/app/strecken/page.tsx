"use client";

import * as React from "react";
import useSWR from "swr";
import { toast } from "sonner";
import { AlertTriangle, Loader2, Route as RouteIcon, Trash2 } from "lucide-react";

import { api } from "@/lib/api";
import type { Watch } from "@/lib/types";
import { Button } from "@/components/ui/button";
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
import { LineBadge, Route } from "@/components/bits";

export default function WatchesPage() {
  const { data: watches, error, mutate } = useSWR<Watch[]>("/api/watches");
  const { mutate: mutateStatus } = useStatus();
  const refresh = () => {
    mutate();
    mutateStatus();
  };

  return (
    <>
      <PageHeader title="Strecken" description="Hier achtet der Tracker rund um die Uhr auf Verspätungen.">
        <AddWatchDialog onAdded={refresh} />
      </PageHeader>
      {error ? (
        <EmptyState icon={<AlertTriangle />} title="Konnte nicht laden">
          {error.message}
        </EmptyState>
      ) : !watches ? (
        <Skeleton className="h-[72px] rounded-xl" />
      ) : watches.length === 0 ? (
        <EmptyState icon={<RouteIcon />} title="Noch keine Strecke">
          Leg deine Pendelstrecke an, dann geht&apos;s los.
        </EmptyState>
      ) : (
        <ul className="divide-y overflow-hidden rounded-xl border bg-background shadow-xs">
          {watches.map((w) => (
            <li key={w.id} className="flex items-center gap-4 px-4 py-3.5">
              <div className="min-w-0 flex-1 space-y-1.5">
                <p className="truncate font-medium">
                  <Route from={w.from_name} to={w.to_name} both={w.both} />
                </p>
                <div className="flex flex-wrap gap-1">
                  {w.lines.map((l) => (
                    <LineBadge key={l} name={l} />
                  ))}
                </div>
              </div>
              <RemoveButton w={w} onRemoved={refresh} />
            </li>
          ))}
        </ul>
      )}
    </>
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
        <Button variant="ghost" size="icon" title="Entfernen" className="text-muted-foreground hover:text-sev-3">
          <Trash2 />
          <span className="sr-only">Entfernen</span>
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>Strecke entfernen?</DialogTitle>
          <DialogDescription>
            <Route from={w.from_name} to={w.to_name} both={w.both} /> wird nicht mehr überwacht. Schon erkannte
            Verspätungen bleiben.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Behalten</Button>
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
