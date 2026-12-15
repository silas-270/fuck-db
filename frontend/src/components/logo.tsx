import { cn } from "@/lib/utils";

/** Bildmarke: ein Fallblatt mit „F*“. Gleiche Form in app/icon.svg. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 32 32"
      aria-hidden
      className={cn("size-8 shrink-0", className)}
    >
      <rect width="32" height="32" rx="5" className="fill-tafel" />
      <path
        d="M5.5 6H17v4H10v4.2h6v4h-6V26H5.5z"
        className="fill-tafel-foreground"
      />
      <path
        d="M23 5v12M17.8 8l10.4 6M28.2 8l-10.4 6"
        strokeWidth="2.8"
        className="stroke-[oklch(0.72_0.16_80)] dark:stroke-gelb"
      />
      {/* Scharnier */}
      <path d="M0 18.6h32v.8H0z" className="fill-black/45" />
    </svg>
  );
}

/** Wortmarke „F*ckDB“ als Fallblattanzeige, ein Blatt je Zeichen. Steht ohne Bildmarke. */
export function Wordmark({ className }: { className?: string }) {
  return (
    <span
      role="img"
      aria-label="FuckDB"
      className={cn(
        "inline-flex gap-[0.08em] leading-none font-bold",
        className,
      )}
    >
      {[..."F*ckDB"].map((ch, i) => (
        <span
          key={i}
          aria-hidden
          className="relative flex h-[1.5em] w-[1em] items-center justify-center overflow-hidden rounded-[0.16em] bg-tafel text-tafel-foreground"
        >
          {ch === "*" ? (
            <span className="translate-y-[0.2em] text-[1.6em] text-[oklch(0.72_0.16_80)] dark:text-gelb">
              *
            </span>
          ) : (
            ch
          )}
          <span className="absolute inset-x-0 top-1/2 h-px bg-black/45" />
        </span>
      ))}
    </span>
  );
}

/** Logo: die Anzeige selbst, ohne Bild daneben */
export function Logo({
  className,
  size = "md",
}: {
  className?: string;
  size?: "md" | "lg";
}) {
  return (
    <Wordmark
      className={cn(size === "lg" ? "text-4xl" : "text-lg", className)}
    />
  );
}
