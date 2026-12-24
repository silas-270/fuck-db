"use client";

import { useRouter } from "next/navigation";
import { AlertTriangle } from "lucide-react";

import { dateTime } from "@/lib/format";
import { health, useStatus } from "@/components/app-shell";
import { Banner } from "@/components/banner";
import { ActiveTrip, ArrivalQuestions, useCheckins } from "@/components/checkins";
import { ConnectionList } from "@/components/connection-list";

export default function BoardPage() {
  const router = useRouter();
  const { active, open, loading } = useCheckins();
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

      <ArrivalQuestions items={open} />

      {loading ? null : active ? (
        <ActiveTrip c={active} />
      ) : (
        <ConnectionList
          onPick={(c) =>
            router.push(`/unterwegs/?from=${c.from.eva}&to=${c.to.eva}`)
          }
        />
      )}
    </div>
  );
}
