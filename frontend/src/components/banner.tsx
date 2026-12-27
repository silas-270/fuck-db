import { ChevronRight, CircleAlert, type LucideIcon } from "lucide-react";

import { cn } from "@/lib/utils";

const TONE = {
  signal: "bg-gelb text-gelb-foreground",
  stoerung: "bg-sev-3 text-white",
};

/** Hinweis als Ticket: links der farbige Abriss mit dem Zeichen, rechts die Durchsage.
    Mit onClick führt er irgendwohin, sonst ist er eine Durchsage. */
export function Banner({
  tone,
  icon: Icon,
  title,
  children,
  onClick,
}: {
  tone: keyof typeof TONE;
  icon: LucideIcon;
  title: React.ReactNode;
  children: React.ReactNode;
  onClick?: () => void;
}) {
  const box =
    "group flex w-full animate-in overflow-hidden rounded-2xl text-left duration-300 fade-in-0 slide-in-from-top-1";
  const content = (
    <>
      <span
        className={cn(
          "cut-r flex w-14 shrink-0 items-center justify-center",
          TONE[tone],
        )}
      >
        <Icon className="size-5" />
      </span>
      <span className="cut-l flex min-w-0 flex-1 items-center gap-2 bg-card py-3.5 pr-3 pl-4 transition-colors group-[button]:group-hover:bg-accent">
        <span className="min-w-0 flex-1">
        <span className="block font-semibold text-pretty">{title}</span>
        <span className="block text-sm text-pretty text-muted-foreground">
          {children}
        </span>
        </span>
        {onClick && (
          <ChevronRight className="size-5 shrink-0 text-muted-foreground" />
        )}
      </span>
    </>
  );
  if (!onClick)
    return (
      <div role="alert" className={box}>
        {content}
      </div>
    );
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        box,
        "outline-none focus-visible:ring-[3px] focus-visible:ring-ring",
      )}
    >
      {content}
    </button>
  );
}

/** Fehler in einem Formular: Text mit Zeichen, keine eigene Fläche */
export function FormError({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <p
      role="alert"
      className={cn("flex gap-2 text-sm text-pretty text-destructive", className)}
    >
      <CircleAlert className="mt-0.5 size-4 shrink-0" />
      <span className="min-w-0">{children}</span>
    </p>
  );
}
