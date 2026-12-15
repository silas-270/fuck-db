"use client";

import { ArrowLeftRight, ArrowRight } from "lucide-react";

import type { Station } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { StationPicker } from "@/components/station-picker";

/** Von und Nach, dazu hin und zurück oder nur hin: auf dem Desktop als Pfeil zwischen den Feldern, auf dem Handy als
    Umschalter darunter. Nur zurück gibt es nicht, das ist hin andersherum. */
export function RoutePicker({
  id = "route",
  from,
  to,
  both,
  onFrom,
  onTo,
  onBoth,
  autoFocus,
}: {
  id?: string;
  from: Station | null;
  to: Station | null;
  both: boolean;
  onFrom: (s: Station | null) => void;
  onTo: (s: Station | null) => void;
  onBoth: (both: boolean) => void;
  autoFocus?: boolean;
}) {
  const label = both ? "Hin und zurück" : "Nur hin";
  return (
    <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] sm:items-center sm:gap-2">
      <StationPicker
        id={`${id}-from`}
        label="Von"
        value={from}
        onChange={onFrom}
        autoFocus={autoFocus}
      />
      <Button
        type="button"
        variant="outline"
        size="icon-row"
        className="hidden sm:inline-flex"
        onClick={() => onBoth(!both)}
        title={label}
        aria-label={`${label}, zum Wechseln klicken`}
      >
        {both ? <ArrowLeftRight /> : <ArrowRight />}
      </Button>
      <StationPicker id={`${id}-to`} label="Nach" value={to} onChange={onTo} />
      <ToggleGroup
        type="single"
        value={both ? "both" : "fwd"}
        onValueChange={(v) => v && onBoth(v === "both")}
        className="sm:hidden"
      >
        <ToggleGroupItem value="both">Hin und zurück</ToggleGroupItem>
        <ToggleGroupItem value="fwd">Nur hin</ToggleGroupItem>
      </ToggleGroup>
    </div>
  );
}
