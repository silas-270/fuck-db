"use client";

import * as React from "react";
import useSWR from "swr";
import { toast } from "sonner";
import { Loader2, Trash2 } from "lucide-react";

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
import { PageHeader, useStatus } from "@/components/app-shell";
import { Board, BoardRow, BoardSkeleton, Count, ErrorNotice, Notice } from "@/components/board";
import { AddWatchDialog } from "@/components/add-watch-dialog";
import { LineBadge, Route } from "@/components/bits";
import { RouteMap } from "@/components/route-map";

export default function WatchesPage() {
  const { data: watches, error, mutate } = useSWR<Watch[]>("/api/watches");
  const { mutate: mutateStatus } = useStatus();
  const refresh = () => {
    mutate();
    mutateStatus();
  };

  return (
    <>
      <PageHeader title="Strecken">
        <AddWatchDialog onAdded={refresh} />
      </PageHeader>
      {!!watches?.length && <RouteMap watches={watches} />}
      <Board title={<>Überwacht {!!watches?.length && <Count n={watches.length} />}</>}>
        {error ? (
          <ErrorNotice error={error} onRetry={() => mutate()} />
        ) : !watches ? (
          <BoardSkeleton rows={2} tile={false} />
        ) : watches.length === 0 ? (
          <Notice title="Noch keine Strecke. Der Tracker wartet auf Fahrgäste.">
            Leg deine Pendelstrecke an, dann wird jeder Nahverkehrszug darauf beobachtet.
          </Notice>
        ) : (
          watches.map((w) => (
            <BoardRow key={w.id}>
              <div className="flex min-w-0 flex-1 flex-col gap-1.5 sm:flex-row sm:items-center sm:justify-between sm:gap-6">
                <p className="text-pretty">
                  <Route from={w.from_name} to={w.to_name} both={w.both} />
                </p>
                <div className="flex flex-wrap gap-1 sm:justify-end">
                  {w.lines.map((l) => (
                    <LineBadge key={l} name={l} />
                  ))}
                </div>
              </div>
              <RemoveButton w={w} onRemoved={refresh} />
            </BoardRow>
          ))
        )}
      </Board>
      <p className="mt-3 px-1 text-xs text-muted-foreground">
        Überwacht werden alle Nahverkehrszüge, die beide Bahnhöfe bedienen. Die Linien sind nur ein Hinweis.
      </p>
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
        <Button variant="ghost" size="icon" title="Entfernen" className="-mr-2 text-muted-foreground hover:bg-destructive/10 hover:text-destructive">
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
