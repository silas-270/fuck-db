"use client";

import * as React from "react";
import useSWR from "swr";
import { toast } from "sonner";
import { LogOut, Trash2, UserPlus } from "lucide-react";

import { api, setToken, signOut } from "@/lib/api";
import type { Invite, Me, NewInvite } from "@/lib/types";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { PageHeader } from "@/components/app-shell";
import {
  Board,
  BoardSkeleton,
  Count,
  ErrorNotice,
  Notice,
} from "@/components/board";
import { InviteRow } from "@/components/invite-row";
import { ProfileBoard } from "@/components/profile-board";

export default function AccountPage() {
  const { data: me } = useSWR<Me>("/api/me");
  const [busy, setBusy] = React.useState(false);

  return (
    <>
      <PageHeader title={me ? me.name : "Konto"}>
        <Button
          variant="outline"
          busy={busy}
          onClick={async () => {
            setBusy(true);
            await signOut();
          }}
        >
          <LogOut /> Abmelden
        </Button>
      </PageHeader>
      <div className="space-y-6">
        <ProfileBoard />
        {me?.is_admin && <Invites />}
      </div>
      <div className="mt-10 border-t pt-6">
        <DeleteAccount />
      </div>
    </>
  );
}

/** Ein Klick (plus Rückfrage), alles weg: keine Datenreste. */
function DeleteAccount() {
  const [busy, setBusy] = React.useState(false);
  async function remove() {
    setBusy(true);
    try {
      await api("/api/me", { method: "DELETE" });
      setToken(null);
    } catch (e) {
      toast.error("Nicht gelöscht", { description: (e as Error).message });
      setBusy(false);
    }
  }
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button
          variant="ghost"
          className="text-destructive hover:bg-destructive/10 hover:text-destructive"
        >
          <Trash2 /> Konto löschen
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>Konto endgültig löschen?</DialogTitle>
          <DialogDescription>
            Auch deine Strecken, Fahrten, Anträge und Rechnungen werden
            gelöscht.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Behalten</Button>
          </DialogClose>
          <Button variant="destructive" onClick={remove} busy={busy}>
            Endgültig löschen
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Admin: Freunde einladen. Ein Link gilt 7 Tage und nur für ein Konto. */
function Invites() {
  const { data: invites, error, mutate } = useSWR<Invite[]>("/api/invites");
  const [busy, setBusy] = React.useState(false);
  const [fresh, setFresh] = React.useState<NewInvite | null>(null);

  async function create() {
    setBusy(true);
    try {
      const inv = await api<NewInvite>("/api/invites", {
        method: "POST",
        body: "{}",
      });
      setFresh(inv);
      mutate();
    } catch (err) {
      toast.error((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: number) {
    try {
      await api(`/api/invites/${id}`, { method: "DELETE" });
      mutate();
    } catch (err) {
      toast.error((err as Error).message);
    }
  }

  return (
    <Board
      title={
        <>Einladungen {!!invites?.length && <Count n={invites.length} />}</>
      }
      aside={
        <Button variant="outline" size="sm" onClick={create} busy={busy}>
          <UserPlus /> Einladen
        </Button>
      }
    >
      {error ? (
        <ErrorNotice error={error} onRetry={() => mutate()} />
      ) : !invites ? (
        <BoardSkeleton rows={1} tile={false} />
      ) : invites.length === 0 ? (
        <Notice title="Keine offenen Einladungen" />
      ) : (
        invites.map((i) => (
          <InviteRow
            key={i.id}
            invite={i}
            url={fresh?.id === i.id ? fresh.url : undefined}
            onRemove={() => remove(i.id)}
          />
        ))
      )}
    </Board>
  );
}
