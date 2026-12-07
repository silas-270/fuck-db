import { cn } from "@/lib/utils";

/** Bildmarke: Bahnsteigschild mit „+20“ – ab 20 Minuten gibt es Geld zurück. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden className={cn("size-8 shrink-0", className)}>
      <rect width="32" height="32" rx="2" className="fill-tafel" />
      <g className="fill-none stroke-gelb" strokeWidth="2.6" strokeLinecap="square" strokeLinejoin="miter">
        <path d="M4.5 14.5h5.6M7.3 11.7v5.6" />
        <path d="M13 11q0-3 3-3t3 3q0 2.2-5.7 10h6" />
        <rect x="21.8" y="8" width="5.6" height="13" rx="2.8" />
      </g>
      <rect x="4" y="25" width="24" height="1.6" className="fill-gelb" />
    </svg>
  );
}

/** Bildmarke + Wortmarke „plus20“ */
export function Logo({ className, size = "md" }: { className?: string; size?: "md" | "lg" }) {
  return (
    <span className={cn("inline-flex items-center gap-2", className)}>
      <LogoMark className={size === "lg" ? "size-14" : undefined} />
      <span className={cn("font-display leading-none font-bold tracking-tight", size === "lg" ? "text-4xl" : "text-xl")}>
        plus20
      </span>
    </span>
  );
}
