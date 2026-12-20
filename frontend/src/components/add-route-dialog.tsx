"use client";

import * as React from "react";
import { toast } from "sonner";

import { api } from "@/lib/api";
import type { RouteIdea } from "@/lib/types";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { RoutePicker, useRouteDraft } from "@/components/route-picker";
import { useStatus } from "@/components/app-shell";

export const routeBody = (r: Pick<RouteIdea, "stops" | "both">) =>
  JSON.stringify({ stops: r.stops.map((s) => s.eva), both: r.both });

/** `children` ist der Knopf, der den Dialog öffnet; `initial` füllt ihn vor (Vorschlag anpassen) */
export function AddRouteDialog({
  children,
  initial,
  onAdded,
}: {
  children: React.ReactNode;
  initial?: RouteIdea;
  onAdded: () => void;
}) {
  const [open, setOpen] = React.useState(false);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{children}</DialogTrigger>
      {/* Der Inhalt entsteht bei jedem Öffnen neu, also immer mit frischem Formular */}
      <DialogContent>
        <AddRouteForm
          initial={initial}
          onDone={() => {
            setOpen(false);
            onAdded();
          }}
        />
      </DialogContent>
    </Dialog>
  );
}

function AddRouteForm({
  initial,
  onDone,
}: {
  initial?: RouteIdea;
  onDone: () => void;
}) {
  const draft = useRouteDraft(initial);
  const [saving, setSaving] = React.useState(false);
  const { data: status } = useStatus();

  async function save() {
    setSaving(true);
    try {
      await api("/api/routes", { method: "POST", body: routeBody(draft) });
      toast.success("Route wird jetzt überwacht");
      onDone();
    } catch (e) {
      toast.error("Nicht gespeichert", { description: (e as Error).message });
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <DialogHeader>
        <DialogTitle>{initial ? "Route anpassen" : "Neue Route"}</DialogTitle>
        <DialogDescription className="sr-only">
          Von wo nach wo fährst du, und wo steigst du um?
        </DialogDescription>
      </DialogHeader>

      <RoutePicker draft={draft} autoFocus={!initial} />

      {status?.demo && draft.legs.some((l) => l.missing.length > 0) && (
        <p className="text-xs text-muted-foreground">
          Demo-Modus: Es fahren nur simulierte Züge (z. B. Adorf – Grünau).
        </p>
      )}

      <DialogFooter>
        <Button
          onClick={save}
          busy={saving}
          disabled={!draft.ready}
          className="w-full sm:w-auto"
        >
          Überwachen
        </Button>
      </DialogFooter>
    </>
  );
}
