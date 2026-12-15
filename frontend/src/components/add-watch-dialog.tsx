"use client";

import * as React from "react";
import useSWR from "swr";
import { toast } from "sonner";
import { Loader2, Plus } from "lucide-react";

import { api } from "@/lib/api";
import type { Connections, Station } from "@/lib/types";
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
import { RoutePicker } from "@/components/route-picker";
import { LineBadge, RouteArrow } from "@/components/bits";
import { useStatus } from "@/components/app-shell";

export function AddWatchDialog({ onAdded }: { onAdded: () => void }) {
  const [open, setOpen] = React.useState(false);
  const [key, setKey] = React.useState(0); // neu öffnen = leeres Formular
  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        setOpen(o);
        if (o) setKey((k) => k + 1);
      }}
    >
      <DialogTrigger asChild>
        <Button>
          {/* 3 = 2 px Strich, so kräftig wie die Schrift */}
          <Plus strokeWidth={3} /> Strecke
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-xl">
        <AddWatchForm
          key={key}
          onDone={() => {
            setOpen(false);
            onAdded();
          }}
        />
      </DialogContent>
    </Dialog>
  );
}

function AddWatchForm({ onDone }: { onDone: () => void }) {
  const [from, setFrom] = React.useState<Station | null>(null);
  const [to, setTo] = React.useState<Station | null>(null);
  const [both, setBoth] = React.useState(true);
  const [saving, setSaving] = React.useState(false);
  const { data: status } = useStatus();

  const ready = from && to && from.eva !== to.eva;
  // Immer beide Richtungen holen: Richtungswechsel braucht dann keine neue Anfrage
  const { data, error, isLoading } = useSWR<Connections>(
    ready
      ? `/api/connections?from_eva=${from.eva}&to_eva=${to.eva}&direction=both`
      : null,
    { revalidateOnFocus: false },
  );
  const wanted = (["fwd", "back"] as const).filter(
    (k) => both || k === "fwd",
  );
  const missing = data ? wanted.filter((k) => !data[k]?.lines.length) : [];
  const lines = data
    ? [
        ...new Set(
          wanted.flatMap((k) => data[k]?.lines.map((g) => g.line_name) ?? []),
        ),
      ]
    : [];
  const canSave = !!data && missing.length === 0;

  async function save() {
    if (!from || !to) return;
    setSaving(true);
    try {
      await api("/api/watches", {
        method: "POST",
        body: JSON.stringify({
          from_eva: from.eva,
          to_eva: to.eva,
          direction: both ? "both" : "fwd",
        }),
      });
      toast.success("Strecke wird jetzt überwacht");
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
        <DialogTitle>Neue Strecke</DialogTitle>
        <DialogDescription className="sr-only">
          Wo steigst du ein, wo aus?
        </DialogDescription>
      </DialogHeader>

      <RoutePicker
        from={from}
        to={to}
        both={both}
        onFrom={setFrom}
        onTo={setTo}
        onBoth={setBoth}
        autoFocus
      />

      {ready && (
        <div className="grid min-h-12 content-center rounded-lg bg-muted px-3 py-2.5 text-sm dark:bg-field">
          {error ? (
            <p className="text-destructive">{error.message}</p>
          ) : isLoading || !data ? (
            <p className="flex items-center gap-2 text-muted-foreground">
              <Loader2 className="size-4 animate-spin" /> Suche direkte Züge …
            </p>
          ) : (
            <div className="grid gap-2">
              {lines.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="mr-1 text-muted-foreground">Direkt mit</span>
                  {lines.map((l) => (
                    <LineBadge key={l} name={l} />
                  ))}
                </div>
              )}
              {missing.map((k) => (
                <p key={k} className="text-destructive">
                  {k === "fwd" ? from.name : to.name} <RouteArrow />{" "}
                  {k === "fwd" ? to.name : from.name}: kein direkter Nahverkehrszug.
                </p>
              ))}
              {missing.length > 0 && status?.demo && (
                <p className="text-xs text-muted-foreground">
                  Demo-Modus: Es fahren nur simulierte Züge (z. B. Adorf –
                  Grünau).
                </p>
              )}
            </div>
          )}
        </div>
      )}

      <DialogFooter>
        <Button
          onClick={save}
          busy={saving}
          disabled={!canSave}
          className="w-full sm:w-auto"
        >
          Überwachen
        </Button>
      </DialogFooter>
    </>
  );
}
