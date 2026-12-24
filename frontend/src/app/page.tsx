"use client";

import { AlertTriangle } from "lucide-react";

import { dateTime } from "@/lib/format";
import { health, useStatus } from "@/components/app-shell";
import { Banner } from "@/components/banner";
import { ConnectionList } from "@/components/connection-list";

export default function BoardPage() {
  const { data: status } = useStatus();
  const h = status && health(status);

  return (
    <div className="space-y-6">
      {h && !h.ok && (
        <Banner
          tone="stoerung"
          icon={AlertTriangle}
          title={`Betriebsstörung: ${h.problem}`}
        >
          {h.since
            ? `Verspätungen fehlen seit ${dateTime(h.since)}`
            : "Neue Verspätungen fehlen"}
        </Banner>
      )}

      <ConnectionList />
    </div>
  );
}
