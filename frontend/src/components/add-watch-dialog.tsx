"use client";

import * as React from "react";
import useSWR from "swr";
import { toast } from "sonner";
import { Loader2, Plus } from "lucide-react";

import { api } from "@/lib/api";
import type { Connections, Direction, Station } from "@/lib/types";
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
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { StationPicker } from "@/components/station-picker";
import { LineBadge } from "@/components/bits";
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
        <Button className="gap-1">
          {/* 3 = 2 px Strich, so kräftig wie die Schrift; -ml gleicht den Leerraum im Icon aus */}
          <Plus strokeWidth={3} className="-ml-0.5" />
          <span className="trim-caps">Strecke</span>
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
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
  const [direction, setDirection] = React.useState<Direction>("both");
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
    (k) => direction === "both" || direction === k,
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
        body: JSON.stringify({ from_eva: from.eva, to_eva: to.eva, direction }),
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
        <DialogDescription>
          Wo steigst du ein, wo aus? Überwacht wird jeder Nahverkehrszug
          dazwischen.
        </DialogDescription>
      </DialogHeader>

      <div className="grid gap-3">
        <StationPicker
          id="from"
          label="Von"
          placeholder="Bahnhof suchen"
          value={from}
          onChange={setFrom}
          autoFocus
        />
        <StationPicker
          id="to"
          label="Nach"
          placeholder="Bahnhof suchen"
          value={to}
          onChange={setTo}
        />
      </div>

      <ToggleGroup
        type="single"
        value={direction}
        onValueChange={(v) => v && setDirection(v as Direction)}
      >
        <ToggleGroupItem value="both">Hin und zurück</ToggleGroupItem>
        <ToggleGroupItem value="fwd">Nur hin</ToggleGroupItem>
        <ToggleGroupItem value="back">Nur zurück</ToggleGroupItem>
      </ToggleGroup>

      {ready && (
        <div className="min-h-12 rounded-lg bg-muted px-3 py-2.5 text-sm dark:bg-field">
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
                  {k === "fwd"
                    ? `${from.name} → ${to.name}`
                    : `${to.name} → ${from.name}`}
                  : kein direkter Nahverkehrszug.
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
          disabled={!canSave || saving}
          className="w-full sm:w-auto"
        >
          {saving && <Loader2 className="animate-spin" />}
          Überwachen
        </Button>
      </DialogFooter>
    </>
  );
}
