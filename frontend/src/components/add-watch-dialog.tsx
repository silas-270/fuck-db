"use client";

import * as React from "react";
import useSWR from "swr";
import { toast } from "sonner";
import { ArrowLeft, ArrowLeftRight, ArrowRight, Info, Link2, Loader2, Plus } from "lucide-react";

import { api } from "@/lib/api";
import type { Connections, Direction, Leg, Station } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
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
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { StationPicker } from "@/components/station-picker";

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
          <Plus /> Strecke
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-2xl">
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

  const ready = from && to;
  const { data, error, isLoading } = useSWR<Connections>(
    ready ? `/api/connections?from_eva=${from.eva}&to_eva=${to.eva}&direction=both` : null,
    { revalidateOnFocus: false },
  );
  const legs = (["fwd", "back"] as const).filter((k) => direction === "both" || direction === k);
  const canSave = !!data && legs.every((k) => data[k]?.lines.length);

  async function save() {
    if (!from || !to) return;
    setSaving(true);
    try {
      await api("/api/watches", {
        method: "POST",
        body: JSON.stringify({ from_eva: from.eva, to_eva: to.eva, direction }),
      });
      toast.success("Strecke gespeichert", { description: `${from.name} → ${to.name}` });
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
        <DialogTitle>Strecke hinzufügen</DialogTitle>
        <DialogDescription>Einstieg und Ausstieg wählen. Überwacht werden alle Nahverkehrszüge dazwischen.</DialogDescription>
      </DialogHeader>

      <div className="grid gap-4 sm:grid-cols-2">
        <StationPicker id="from" label="Von" placeholder="z. B. Heilbronn Hbf" value={from} onChange={setFrom} autoFocus />
        <StationPicker id="to" label="Nach" placeholder="z. B. Stuttgart Hbf" value={to} onChange={setTo} />
      </div>

      {ready && (
        <div className="grid gap-4">
          <ToggleGroup
            type="single"
            value={direction}
            onValueChange={(v) => v && setDirection(v as Direction)}
            aria-label="Richtung"
          >
            <ToggleGroupItem value="both">
              <ArrowLeftRight /> Hin und zurück
            </ToggleGroupItem>
            <ToggleGroupItem value="fwd">
              <ArrowRight /> Hinfahrt
            </ToggleGroupItem>
            <ToggleGroupItem value="back">
              <ArrowLeft /> Rückfahrt
            </ToggleGroupItem>
          </ToggleGroup>

          {error ? (
            <p className="rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-sm text-destructive">
              {error.message}
            </p>
          ) : isLoading || !data ? (
            <div className="grid gap-3">
              <p className="flex items-center gap-2 text-sm text-muted-foreground">
                <Loader2 className="size-4 animate-spin" /> Suche direkte Verbindungen …
              </p>
              <Skeleton className="h-24" />
            </div>
          ) : (
            <div className="grid gap-3">
              {legs.map((k) => data[k] && <LegView key={k} leg={data[k]} />)}
              <p className="flex items-start gap-2 text-xs text-muted-foreground">
                <Info className="mt-px size-3.5 shrink-0" />
                Die Liste ist nur eine Stichprobe. Überwacht werden alle Nahverkehrszüge zwischen beiden Bahnhöfen, auch
                Linien, die hier gerade nicht auftauchen.
              </p>
            </div>
          )}
        </div>
      )}

      <DialogFooter>
        <Button onClick={save} disabled={!canSave || saving}>
          {saving && <Loader2 className="animate-spin" />}
          Strecke speichern
        </Button>
      </DialogFooter>
    </>
  );
}

function LegView({ leg }: { leg: Leg }) {
  return (
    <div className="rounded-lg border p-4">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <p className="font-medium">
          {leg.from_name} <span className="text-muted-foreground">→</span> {leg.to_name}
        </p>
        <span className="text-xs text-muted-foreground">Stichprobe {leg.sample}, 12–20 Uhr</span>
      </div>
      {leg.lines.length ? (
        <ul className="grid gap-3">
          {leg.lines.map((g) => (
            <li key={g.line_name} className="grid gap-1 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="secondary" className="font-semibold">
                  {g.line_name}
                </Badge>
                <span className="text-muted-foreground">Richtung {g.towards.join(" / ")}</span>
              </div>
              <p className="text-xs text-muted-foreground tabular-nums">
                {g.trains} {g.trains === 1 ? "Fahrt" : "Fahrten"} · {g.times.join(", ")}
                {g.trains > g.times.length && " …"}
              </p>
              {g.coupled.map((n) => (
                <p key={n} className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <Link2 className="size-3" /> {n}
                </p>
              ))}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-destructive">Keine Nahverkehrszüge gefunden.</p>
      )}
      {leg.stops.length > 0 && (
        <p className="mt-3 border-t pt-3 text-xs leading-relaxed text-muted-foreground">
          {leg.stops.length} Halte: {leg.stops.map((s) => s.name).join(" → ")}
        </p>
      )}
      {leg.excluded.length > 0 && (
        <p className="mt-2 text-xs text-muted-foreground">
          Nicht berücksichtigt (Fernverkehr, nicht im Deutschlandticket): {leg.excluded.join(", ")}
        </p>
      )}
    </div>
  );
}
