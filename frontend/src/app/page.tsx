"use client";

import { useRouter } from "next/navigation";
import Link from "next/link";
import { AlertTriangle } from "lucide-react";

import { dateTime } from "@/lib/format";
import { health, useStatus } from "@/components/app-shell";
import { Banner } from "@/components/banner";
import { ArrivalQuestions, RunningTrips, useCheckins } from "@/components/checkins";
import { ConnectionList } from "@/components/connection-list";
import { Button } from "@/components/ui/button";

export default function BoardPage() {
  const router = useRouter();
  const { running, open } = useCheckins();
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

      <ConnectionList
        onPick={(c) =>
          router.push(`/unterwegs/?from=${c.from.eva}&to=${c.to.eva}`)
        }
      />

      <RunningTrips items={running} />

      <div className="grid grid-cols-2 gap-3 sm:flex">
        <Button asChild variant="secondary">
          <Link href="/suche/">
            Fahrt vergessen?
          </Link>
        </Button>
        <Button asChild variant="secondary">
          <Link href="/eintragen/">
            Selbst eintragen
          </Link>
        </Button>
      </div>
    </div>
  );
}
