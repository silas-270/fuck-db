"use client";

import * as React from "react";
import { toast } from "sonner";
import { Trash2 } from "lucide-react";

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

/** Papierkorb am Zeilenende mit Rückfrage; `what` z. B. „Route“, `children` erklärt, was passiert */
export function RemoveButton({
  what,
  children,
  remove,
  onRemoved,
}: {
  what: string;
  children: React.ReactNode;
  remove: () => Promise<unknown>;
  onRemoved: () => void;
}) {
  const [busy, setBusy] = React.useState(false);
  const [open, setOpen] = React.useState(false);
  async function submit() {
    setBusy(true);
    try {
      await remove();
      toast.success(`${what} entfernt`);
      setOpen(false);
      onRemoved();
    } catch (e) {
      toast.error("Nicht entfernt", { description: (e as Error).message });
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          title="Entfernen"
          className="-mr-2 text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
        >
          <Trash2 />
          <span className="sr-only">Entfernen</span>
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>{what} entfernen?</DialogTitle>
          <DialogDescription>{children}</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Behalten</Button>
          </DialogClose>
          <Button variant="destructive" onClick={submit} busy={busy}>
            Entfernen
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
