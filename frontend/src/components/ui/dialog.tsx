"use client";

import * as React from "react";
import { Dialog as DialogPrimitive } from "radix-ui";
import { XIcon } from "lucide-react";

import { cn } from "@/lib/utils";

function Dialog(props: React.ComponentProps<typeof DialogPrimitive.Root>) {
  return <DialogPrimitive.Root data-slot="dialog" {...props} />;
}

function DialogTrigger(
  props: React.ComponentProps<typeof DialogPrimitive.Trigger>,
) {
  return <DialogPrimitive.Trigger data-slot="dialog-trigger" {...props} />;
}

function DialogClose(
  props: React.ComponentProps<typeof DialogPrimitive.Close>,
) {
  return <DialogPrimitive.Close data-slot="dialog-close" {...props} />;
}

function DialogOverlay({
  className,
  ...props
}: React.ComponentProps<typeof DialogPrimitive.Overlay>) {
  return (
    <DialogPrimitive.Overlay
      data-slot="dialog-overlay"
      className={cn(
        "fixed inset-0 z-50 bg-black/60 data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:animate-in data-[state=open]:fade-in-0",
        className,
      )}
      {...props}
    />
  );
}

/** Blatt am Handy nach unten wegziehen. Der Griff bewegt es mit dem Finger; weit oder schnell genug schließt,
    sonst federt es zurück, auch wenn der Dialog gerade nicht zugehen darf. */
function useDragToClose() {
  const sheet = React.useRef<HTMLDivElement>(null);
  const close = React.useRef<HTMLButtonElement>(null);
  const drag = React.useRef<{
    y: number;
    last: number;
    at: number;
    speed: number; // px je ms, zuletzt
  } | null>(null);

  function move(to: string, animate: boolean) {
    const el = sheet.current;
    if (!el) return;
    el.style.transition = animate ? "transform 180ms ease-out" : "none";
    el.style.transform = to;
  }
  function end(e: React.PointerEvent, cancelled = false) {
    const d = drag.current;
    drag.current = null;
    if (!d) return;
    const dy = Math.max(0, e.clientY - d.y);
    if (cancelled || (dy < 110 && !(dy > 24 && d.speed > 0.4))) {
      move("", true);
      return;
    }
    move("translateY(100%)", true);
    setTimeout(() => {
      const el = sheet.current;
      if (!el) return;
      el.style.animation = "none"; // schon draußen: nicht noch einmal ausblenden
      close.current?.click();
      requestAnimationFrame(() => {
        if (el.isConnected && el.dataset.state === "open") move("", true);
      });
    }, 180);
  }
  const handle = {
    onPointerDown: (e: React.PointerEvent) => {
      if (!e.isPrimary) return;
      e.currentTarget.setPointerCapture(e.pointerId);
      drag.current = {
        y: e.clientY,
        last: e.clientY,
        at: e.timeStamp,
        speed: 0,
      };
    },
    onPointerMove: (e: React.PointerEvent) => {
      const d = drag.current;
      if (!d) return;
      const dt = e.timeStamp - d.at;
      if (dt > 0) d.speed = (e.clientY - d.last) / dt;
      d.last = e.clientY;
      d.at = e.timeStamp;
      move(`translateY(${Math.max(0, e.clientY - d.y)}px)`, false);
    },
    onPointerUp: (e: React.PointerEvent) => end(e),
    onPointerCancel: (e: React.PointerEvent) => end(e, true),
  };
  return { sheet, close, handle };
}

function DialogContent({
  className,
  children,
  ...props
}: React.ComponentProps<typeof DialogPrimitive.Content>) {
  const { sheet, close, handle } = useDragToClose();
  return (
    <DialogPrimitive.Portal>
      <DialogOverlay />
      <DialogPrimitive.Content
        ref={sheet}
        data-slot="dialog-content"
        className={cn(
          // Handy: Blatt am unteren Rand, in Daumenreichweite. Ab sm ein Fenster in der Mitte.
          "fixed inset-x-0 bottom-0 z-50 grid outline-none max-h-[calc(100dvh-2rem)] w-full gap-5 overflow-y-auto overscroll-contain rounded-t-3xl bg-popover p-5 pt-9 pb-[max(1.25rem,env(safe-area-inset-bottom))] shadow-2xl shadow-black/20 duration-200 data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=closed]:slide-out-to-bottom-8 data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:slide-in-from-bottom-8",
          "sm:inset-x-auto sm:top-1/2 sm:bottom-auto sm:left-1/2 sm:max-w-lg sm:-translate-1/2 sm:rounded-2xl sm:p-6",
          className,
        )}
        {...props}
      >
        {children}
        {/* Griff am Handy; die Zugfläche reicht über den Titel */}
        <div
          aria-hidden
          {...handle}
          className="absolute inset-x-0 top-0 flex h-16 cursor-grab touch-none justify-center pt-3 sm:hidden"
        >
          <span className="h-1.5 w-11 rounded-full bg-foreground/25" />
        </div>
        {/* Kreuz nur im Fenster; am Handy bleibt es für Screenreader */}
        <DialogPrimitive.Close
          ref={close}
          className="text-muted-foreground outline-none transition-colors max-sm:sr-only sm:absolute sm:top-3 sm:right-3 sm:flex sm:size-10 sm:items-center sm:justify-center sm:rounded-xl sm:hover:bg-accent sm:hover:text-foreground sm:focus-visible:focus-ring sm:focus-visible:outline-offset-2 [&_svg]:size-5"
        >
          <XIcon />
          <span className="sr-only">Schließen</span>
        </DialogPrimitive.Close>
      </DialogPrimitive.Content>
    </DialogPrimitive.Portal>
  );
}

function DialogHeader({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="dialog-header"
      className={cn("flex flex-col gap-2 text-left sm:pr-10", className)}
      {...props}
    />
  );
}

function DialogFooter({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="dialog-footer"
      className={cn(
        "flex flex-col-reverse gap-2 sm:flex-row sm:justify-end",
        className,
      )}
      {...props}
    />
  );
}

function DialogTitle({
  className,
  ...props
}: React.ComponentProps<typeof DialogPrimitive.Title>) {
  return (
    <DialogPrimitive.Title
      data-slot="dialog-title"
      className={cn(
        "text-xl leading-tight font-semibold tracking-tight",
        className,
      )}
      {...props}
    />
  );
}

function DialogDescription({
  className,
  ...props
}: React.ComponentProps<typeof DialogPrimitive.Description>) {
  return (
    <DialogPrimitive.Description
      data-slot="dialog-description"
      className={cn("text-sm text-muted-foreground", className)}
      {...props}
    />
  );
}

export {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
};
