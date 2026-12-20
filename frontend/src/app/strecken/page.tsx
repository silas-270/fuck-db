"use client";

import * as React from "react";
import useSWR from "swr";
import { toast } from "sonner";
import { Plus } from "lucide-react";

import { api } from "@/lib/api";
import type { RouteIdea, Routes, Watch } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { PageHeader, useStatus } from "@/components/app-shell";
import { Board, BoardSkeleton, Count, ErrorNotice, Notice } from "@/components/board";
import { AddRouteDialog, routeBody } from "@/components/add-route-dialog";
import { groupWays, RouteRow, RouteTitle } from "@/components/route-rows";
import { RemoveButton } from "@/components/remove-button";
import { RouteMap } from "@/components/route-map";

export default function RoutesPage() {
  const { data, error, mutate } = useSWR<Routes>("/api/routes");
  const { data: watches, mutate: mutateWatches } = useSWR<Watch[]>("/api/watches");
  const { mutate: mutateStatus } = useStatus();
  const refresh = () => {
    mutate();
    mutateWatches();
    mutateStatus();
  };
  const { routes, suggestions = [] } = data ?? {};

  return (
    <>
      <PageHeader title="Routen">
        <AddRouteDialog onAdded={refresh}>
          <Button>
            {/* 3 = 2 px Strich, so kräftig wie die Schrift */}
            <Plus strokeWidth={3} /> Route
          </Button>
        </AddRouteDialog>
      </PageHeader>
      <div className="space-y-6">
        {!!watches?.length && (
          <div className="empty:hidden">
            <RouteMap watches={watches} />
          </div>
        )}
        {suggestions.length > 0 && (
          <Board title="Vorschläge aus deinen Strecken">
            {suggestions.map((s) => (
              <RouteRow
                key={s.stops.map((x) => x.eva).join()}
                ways={[s]}
                actions={() => <SuggestionActions s={s} onDone={refresh} />}
              />
            ))}
          </Board>
        )}
        {(error || !routes || routes.length > 0 || !suggestions.length) && (
          <Board title={<>Überwacht {!!routes?.length && <Count n={routes.length} />}</>}>
            {error ? (
              <ErrorNotice error={error} onRetry={() => mutate()} />
            ) : !routes ? (
              <BoardSkeleton rows={2} tile={false} />
            ) : routes.length === 0 ? (
              <Notice title="Noch keine Route" />
            ) : (
              groupWays(routes).map((ways) => (
                <RouteRow
                  key={ways[0].id}
                  ways={ways}
                  actions={(r) => (
                    <RemoveRoute
                      r={r}
                      remove={() => api(`/api/routes/${r.id}`, { method: "DELETE" })}
                      onRemoved={refresh}
                    />
                  )}
                />
              ))
            )}
          </Board>
        )}
      </div>
      <p className="mt-3 px-1 text-xs text-muted-foreground">
        Überwacht werden alle Nahverkehrszüge auf deinen Routen. Die Linien sind nur ein Hinweis.
      </p>
    </>
  );
}

function SuggestionActions({ s, onDone }: { s: RouteIdea; onDone: () => void }) {
  const [busy, setBusy] = React.useState(false);
  async function take() {
    setBusy(true);
    try {
      await api("/api/routes", { method: "POST", body: routeBody(s) });
      toast.success("Route übernommen");
      onDone();
    } catch (e) {
      toast.error("Nicht übernommen", { description: (e as Error).message });
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="flex w-full items-center gap-2 sm:w-auto">
      <Button onClick={take} busy={busy} className="flex-1 sm:flex-none">
        Übernehmen
      </Button>
      <AddRouteDialog initial={s} onAdded={onDone}>
        <Button variant="outline" className="flex-1 sm:flex-none">
          Anpassen
        </Button>
      </AddRouteDialog>
      <RemoveRoute
        r={s}
        remove={() => api("/api/routes/dismiss", { method: "POST", body: routeBody(s) })}
        onRemoved={onDone}
      />
    </div>
  );
}

function RemoveRoute({
  r,
  remove,
  onRemoved,
}: {
  r: RouteIdea;
  remove: () => Promise<unknown>;
  onRemoved: () => void;
}) {
  const via = r.stops.slice(1, -1).map((s) => s.name);
  return (
    <RemoveButton what="Route" remove={remove} onRemoved={onRemoved}>
      <RouteTitle r={r} />
      {via.length > 0 && ` über ${via.join(", ")}`} wird nicht mehr überwacht. Schon erkannte Verspätungen bleiben.
    </RemoveButton>
  );
}
