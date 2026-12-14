"use client";

import * as React from "react";
import useSWR from "swr";
import { toast } from "sonner";
import { Check, Copy, Loader2, LogOut, Trash2, UserPlus } from "lucide-react";

import { api, setToken, signOut } from "@/lib/api";
import { dateTime } from "@/lib/format";
import type { Invite, Me, NewInvite } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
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
import { Board, BoardRow, BoardSkeleton, Count, ErrorNotice, Notice } from "@/components/board";
import { ProfileBoard } from "@/components/profile-board";

export default function AccountPage() {
  const { data: me } = useSWR<Me>("/api/me");
  const [busy, setBusy] = React.useState(false);

  return (
    <>
      <PageHeader title={me ? me.name : "Konto"}>
        <Button
          variant="outline"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            await signOut();
          }}
        >
          {busy ? <Loader2 className="animate-spin" /> : <LogOut />} Abmelden
        </Button>
      </PageHeader>
      <div className="space-y-8">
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
        <Button variant="ghost" className="text-destructive hover:bg-destructive/10 hover:text-destructive">
          <Trash2 /> Konto löschen
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>Konto endgültig löschen?</DialogTitle>
          <DialogDescription>
            Strecken, Fahrten, Verspätungen, Anträge und Rechnungen werden gelöscht. Das lässt sich nicht
            rückgängig machen. Den Passkey auf deinem Gerät kannst du danach in den Einstellungen entfernen.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Behalten</Button>
          </DialogClose>
          <Button variant="destructive" onClick={remove} disabled={busy}>
            {busy && <Loader2 className="animate-spin" />}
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
  const [note, setNote] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [fresh, setFresh] = React.useState<NewInvite | null>(null);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const inv = await api<NewInvite>("/api/invites", { method: "POST", body: JSON.stringify({ note }) });
      setFresh(inv);
      setNote("");
      mutate();
    } catch (err) {
      toast.error((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <form onSubmit={create} className="flex gap-2">
        <Input
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Für wen? (z. B. Max)"
          maxLength={60}
          aria-label="Für wen ist die Einladung"
          className="max-w-xs"
        />
        <Button type="submit" disabled={busy}>
          {busy ? <Loader2 className="animate-spin" /> : <UserPlus />} Einladen
        </Button>
      </form>
      {fresh && <FreshLink invite={fresh} />}
      <Board title={<>Offene Einladungen {!!invites?.length && <Count n={invites.length} />}</>}>
        {error ? (
          <ErrorNotice error={error} onRetry={() => mutate()} />
        ) : !invites ? (
          <BoardSkeleton rows={1} tile={false} />
        ) : invites.length === 0 ? (
          <Notice title="Keine offenen Einladungen.">Eingelöste und abgelaufene Links verschwinden von selbst.</Notice>
        ) : (
          invites.map((i) => (
            <BoardRow key={i.id}>
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium">{i.note || "Ohne Namen"}</p>
                <p className="text-sm text-muted-foreground">gültig bis {dateTime(i.expires_at)}</p>
              </div>
              <Button
                variant="ghost"
                size="icon-sm"
                title="Einladung zurückziehen"
                onClick={async () => {
                  try {
                    await api(`/api/invites/${i.id}`, { method: "DELETE" });
                    if (fresh?.id === i.id) setFresh(null);
                    mutate();
                  } catch (err) {
                    toast.error((err as Error).message);
                  }
                }}
              >
                <Trash2 />
                <span className="sr-only">Einladung zurückziehen</span>
              </Button>
            </BoardRow>
          ))
        )}
      </Board>
    </div>
  );
}

/** Den Link gibt es nur jetzt: Der Server speichert nur seinen Hash. */
function FreshLink({ invite }: { invite: NewInvite }) {
  const [copied, setCopied] = React.useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(invite.url);
      setCopied(true);
    } catch {
      toast.error("Kopieren ging nicht, bitte den Link markieren.");
    }
  }
  return (
    <div className="rounded-xl border bg-card p-4">
      <p className="text-sm font-medium">
        Link für {invite.note || "die neue Person"}: jetzt kopieren und schicken, er wird nicht noch einmal angezeigt.
      </p>
      <div className="mt-3 flex gap-2">
        <Input readOnly value={invite.url} onFocus={(e) => e.target.select()} className="font-mono text-xs" />
        <Button variant="outline" onClick={copy}>
          {copied ? <Check /> : <Copy />} {copied ? "Kopiert" : "Kopieren"}
        </Button>
      </div>
    </div>
  );
}
