"use client";

import * as React from "react";
import { toast } from "sonner";
import { Check, Copy, Trash2 } from "lucide-react";

import { dateTime } from "@/lib/format";
import type { Invite } from "@/lib/types";
import { BoardRow } from "@/components/board";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

/** Offene Einladung. Den Link gibt es nur direkt nach dem Erstellen: Der Server speichert nur seinen Hash. */
export function InviteRow({
  invite,
  url,
  onRemove,
}: {
  invite: Invite;
  url?: string;
  onRemove: () => void;
}) {
  const [copied, setCopied] = React.useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(url!);
      setCopied(true);
    } catch {
      toast.error("Kopieren ging nicht, bitte den Link markieren.");
    }
  }
  return (
    <BoardRow>
      <div className="min-w-0 flex-1 space-y-2">
        {url && (
          <div className="flex gap-2">
            <Input
              readOnly
              value={url}
              onFocus={(e) => e.target.select()}
              aria-label="Einladungslink"
            />
            <Button onClick={copy}>
              {copied ? <Check /> : <Copy />} {copied ? "Kopiert" : "Kopieren"}
            </Button>
          </div>
        )}
        {invite.note && <p className="truncate font-medium">{invite.note}</p>}
        <p className="text-sm text-muted-foreground">
          {url
            ? "Nur jetzt sichtbar"
            : `gültig bis ${dateTime(invite.expires_at)}`}
        </p>
      </div>
      <Button
        variant="ghost"
        size="icon"
        className="-mr-2 text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
        title="Einladung zurückziehen"
        aria-label="Einladung zurückziehen"
        onClick={onRemove}
      >
        <Trash2 />
      </Button>
    </BoardRow>
  );
}
