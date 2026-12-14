"use client";

import * as React from "react";
import "leaflet/dist/leaflet.css";

import type { Watch } from "@/lib/types";
import { fetchShape, type Shape } from "@/lib/route-shape";

const COLORS = [
  "#2563eb",
  "#dc2626",
  "#16a34a",
  "#9333ea",
  "#ea580c",
  "#0891b2",
];

/** Übersichtskarte aller überwachten Strecken (Verlauf von Transitous). */
export function RouteMap({ watches }: { watches: Watch[] }) {
  const el = React.useRef<HTMLDivElement>(null);
  const [failed, setFailed] = React.useState<string[]>([]);

  React.useEffect(() => {
    let cancelled = false;
    let map: import("leaflet").Map | undefined;

    (async () => {
      const L = await import("leaflet");
      if (cancelled || !el.current) return;
      map = L.map(el.current, { scrollWheelZoom: false });
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 18,
        attribution:
          '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · Verlauf: Transitous',
      }).addTo(map);
      map.setView([48.7, 9.8], 7);

      const results = await Promise.all(
        watches.map((w) =>
          fetchShape(w.from_name, w.to_name).catch(() => null as Shape | null),
        ),
      );
      if (cancelled || !map) return;

      const bounds = L.latLngBounds([]);
      const missing: string[] = [];
      results.forEach((shape, i) => {
        const w = watches[i];
        if (!shape || shape.points.length < 2) {
          missing.push(`${w.from_name} – ${w.to_name}`);
          return;
        }
        const color = COLORS[i % COLORS.length];
        L.polyline(shape.points, { color, weight: 4, opacity: 0.85 })
          .bindTooltip(`${w.from_name} – ${w.to_name}`)
          .addTo(map!);
        for (const p of [
          shape.points[0],
          shape.points[shape.points.length - 1],
        ]) {
          L.circleMarker(p, {
            radius: 5,
            color,
            fillColor: "#fff",
            fillOpacity: 1,
            weight: 2,
          }).addTo(map!);
        }
        shape.points.forEach((p) => bounds.extend(p));
      });
      if (bounds.isValid()) map.fitBounds(bounds, { padding: [20, 20] });
      setFailed(missing);
    })();

    return () => {
      cancelled = true;
      map?.remove();
    };
  }, [watches]);

  return (
    <div className="mb-4">
      <div
        ref={el}
        className="h-72 w-full overflow-hidden rounded-lg border sm:h-96"
      />
      {failed.length > 0 && (
        <p className="mt-1 px-1 text-xs text-muted-foreground">
          Kein Verlauf gefunden: {failed.join(", ")}
        </p>
      )}
    </div>
  );
}
