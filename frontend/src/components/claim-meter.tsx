"use client";

import * as React from "react";
import Link from "next/link";
import useSWR, { useSWRConfig } from "swr";
import { toast } from "sonner";
import {
  ChevronRight,
  FileText,
  KeyRound,
  Loader2,
  Mail,
  Receipt,
  Upload,
} from "lucide-react";

import { api, openFile, uploadReceipt } from "@/lib/api";
import { buildClaim, sendClaim, type BuiltClaim } from "@/lib/claim-package";
import { dateTime, dayMonth, duration, euro, monthLabel } from "@/lib/format";
import { passkeyError } from "@/lib/passkey";
import {
  profileComplete,
  useUnlockedProfile,
  useUnlocking,
  type ProfileState,
} from "@/lib/profile";
import { UnlockControls } from "@/components/profile-board";
import type { Claim } from "@/lib/types";
import { useMonth } from "@/lib/use-month";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { Flip } from "@/components/board";
import { useStatus } from "@/components/app-shell";

/** Was gerade Sache ist, in einem Satz */
function headline(c: Claim): string {
  const send = dayMonth(c.sendable_from);
  switch (c.phase) {
    case "sammeln":
      if (!c.due && c.min_for_due !== null)
        return `Noch ${duration(c.min_for_due - c.total_min)} Verspätung, dann zahlt die Bahn`;
      return `Noch ${duration(Math.max(0, c.min_for_cap - c.total_min))} bis zur Obergrenze · Antrag geht am ${send} raus`;
    case "obergrenze":
      return `Obergrenze erreicht · der Antrag steht und geht am ${send} raus`;
    case "beleg_fehlt":
      return "Der Antrag steht, es fehlt nur noch die Rechnung";
    case "bereit":
      return "Antrag fertig zum Senden";
    case "verfallen":
      return "Unter 4 €: für diesen Monat zahlt die Bahn nichts";
    case "verjaehrt":
      return "Verjährt: ein Jahr nach Monatsende ist Schluss";
    case "gesendet":
      return "Beantragt";
  }
}

/** Entschädigung des Monats: Betrag groß, darunter die Leiste in 1,50-€-Feldern mit Auszahlungsgrenze */
export function ClaimMeter() {
  const { month } = useMonth();
  const { data: c, error } = useSWR<Claim>(`/api/claim?month=${month}`, {
    keepPreviousData: true,
    refreshInterval: 60_000,
  });
  if (error && !c) return null; // die Monatstafel darunter zeigt die Störung schon
  if (!c) return <MeterSkeleton />;
  return <ClaimMeterCard claim={c} stale={c.month !== month} />;
}

export function ClaimMeterCard({
  claim: c,
  stale = false,
}: {
  claim: Claim;
  stale?: boolean;
}) {
  return (
    <section
      className={cn(
        "space-y-5 rounded-xl bg-tafel px-5 py-5 text-tafel-foreground transition-opacity sm:px-6",
        stale && "opacity-50",
      )}
      aria-label={`Entschädigung ${monthLabel(c.month)}`}
    >
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div>
          <p className="text-sm text-tafel-foreground/70">
            Entschädigung {monthLabel(c.month)}
          </p>
          <p className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
            <Flip
              value={euro(c.payable_cents)}
              className="text-4xl font-bold tracking-tight text-gelb sm:text-5xl"
            />
            <span className="text-lg text-tafel-foreground/60">
              von {euro(c.cap_cents)}
            </span>
          </p>
        </div>
        <div className="flex w-full flex-wrap gap-2 sm:w-auto">
          <ReceiptDialog claim={c} />
          {c.prepared && <ClaimDialog claim={c} />}
        </div>
      </div>

      <Bar c={c} />

      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 text-sm">
        <p className="font-medium">{headline(c)}</p>
        <p className="text-tafel-foreground/70">
          {c.cases} {c.cases === 1 ? "Fahrt" : "Fahrten"} ·{" "}
          {duration(c.total_min)} · je volle Stunde {euro(c.rate_cents)}
        </p>
      </div>
    </section>
  );
}

/** Karte unter der Statistik: ein vergangener Monat wartet auf Rechnung oder Versand. Klick springt zum ältesten. */
export function PendingClaim() {
  const { month, setMonth } = useMonth();
  const { data: status } = useStatus();
  const pending = status?.pending_claims ?? [];
  const first = pending[0];
  if (!first || first.month === month) return null;
  return (
    <PendingClaimBanner
      month={first.month}
      phase={first.phase}
      more={pending.length - 1}
      onClick={() => setMonth(first.month)}
    />
  );
}

export function PendingClaimBanner({
  month,
  phase,
  more = 0,
  onClick,
}: {
  month: string;
  phase: "beleg_fehlt" | "bereit";
  more?: number;
  onClick?: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex w-full animate-in items-center gap-3 rounded-xl border border-gelb bg-gelb/15 px-5 py-3.5 text-left duration-300 fade-in-0 slide-in-from-top-1 outline-none hover:bg-gelb/25 focus-visible:ring-[3px] focus-visible:ring-ring sm:px-6"
    >
      <Mail className="size-5 shrink-0" />
      <span className="min-w-0 flex-1">
        <span className="block font-semibold">Ausstehender Antrag</span>
        <span className="block text-sm text-muted-foreground">
          {monthLabel(month)} ·{" "}
          {phase === "bereit"
            ? "fertig zum Senden"
            : "es fehlt noch die Rechnung"}
          {more > 0 && ` · und ${more} weitere${more === 1 ? "r" : ""}`}
        </span>
      </span>
      <ChevronRight className="size-5 shrink-0 text-muted-foreground" />
    </button>
  );
}

function Bar({ c }: { c: Claim }) {
  // Geld-Achse 0 … Obergrenze, ein Feld je 1,50 €; das letzte Feld ist kürzer, wenn die Grenze krumm ist
  const n = Math.ceil(c.cap_cents / c.rate_cents);
  const fields = Array.from({ length: n }, (_, i) =>
    Math.min(c.rate_cents, c.cap_cents - i * c.rate_cents),
  );
  // Weg zum nächsten Feld, nur solange der Monat läuft
  const partial =
    c.phase === "sammeln" ? (c.total_min % c.unit_min) / c.unit_min : 0;
  const mark = (c.bagatelle_cents / c.cap_cents) * 100;

  return (
    <div className="space-y-1.5">
      <div className="relative">
        <div
          className="flex gap-1"
          role="img"
          aria-label={`${euro(c.payable_cents)} von ${euro(c.cap_cents)}`}
        >
          {fields.map((v, i) => {
            const fill = i < c.units ? 1 : i === c.units ? partial : 0;
            return (
              <div
                key={i}
                className="relative h-7 overflow-hidden rounded-[5px] bg-tafel-foreground/10"
                style={{ flexGrow: v, flexBasis: 0 }}
              >
                <div
                  className={cn(
                    "absolute inset-y-0 left-0 transition-[width] duration-700 ease-out",
                    i < c.units
                      ? c.due
                        ? "bg-gelb"
                        : "bg-gelb/45"
                      : "bg-gelb/25",
                  )}
                  style={{ width: `${fill * 100}%` }}
                />
              </div>
            );
          })}
        </div>
        {c.min_for_due !== null && (
          <div
            className="pointer-events-none absolute -inset-y-1.5 w-0.5 rounded-full bg-tafel-foreground"
            style={{ left: `${mark}%` }}
          />
        )}
      </div>
      <div className="relative min-h-4 text-xs text-tafel-foreground/70 sm:h-4">
        {c.min_for_due !== null && (
          <span
            className="block sm:absolute sm:-translate-x-1/2 sm:whitespace-nowrap"
            style={{ left: `${mark}%` }}
          >
            über {euro(c.bagatelle_cents)} wird ausgezahlt
          </span>
        )}
        <span className="absolute right-0 hidden sm:inline">Obergrenze</span>
      </div>
    </div>
  );
}

export function MeterSkeleton() {
  return (
    <div
      className="space-y-5 rounded-xl bg-tafel px-5 py-5 sm:px-6"
      aria-hidden
    >
      <div className="space-y-2">
        <Skeleton className="h-4 w-48 bg-tafel-foreground/10" />
        <Skeleton className="h-12 w-56 bg-tafel-foreground/10" />
      </div>
      <Skeleton className="h-7 w-full bg-tafel-foreground/10" />
      <Skeleton className="h-4 w-2/3 bg-tafel-foreground/10" />
    </div>
  );
}

const ghost =
  "border-tafel-foreground/25 bg-transparent text-tafel-foreground hover:bg-tafel-foreground/10 hover:text-tafel-foreground";

/** Rechnung des Monats: hochladen, Preis eintragen. Ohne Rechnung rechnet die Leiste mit einer Prognose. */
function ReceiptDialog({ claim: c }: { claim: Claim }) {
  const [open, setOpen] = React.useState(false);
  const [file, setFile] = React.useState<File | null>(null);
  const [price, setPrice] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const { mutate } = useSWRConfig();
  const r = c.receipt;

  React.useEffect(() => {
    if (open) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setFile(null);
      // mit Rechnung: deren Preis zum Ändern; ohne: leer, dann gilt der bisherige Preis
      setPrice(r ? (r.price_cents / 100).toFixed(2).replace(".", ",") : "");
    }
  }, [open, r]);

  const empty = price.trim() === "";
  const cents = empty
    ? null
    : Math.round(Number(price.replace(/\s|€/g, "").replace(",", ".")) * 100);
  const priceOk =
    cents === null
      ? !r
      : Number.isFinite(cents) && cents >= 100 && cents <= 20_000;
  const effective = cents ?? c.price.cents; // was am Ende gilt
  const changed = file !== null || (r !== null && cents !== r.price_cents);

  async function save() {
    setBusy(true);
    try {
      if (file) await uploadReceipt(c.month, file, cents);
      else
        await api(`/api/receipts/${c.month}/price`, {
          method: "POST",
          body: JSON.stringify({ price_cents: effective }),
        });
      await mutate(`/api/claim?month=${c.month}`);
      mutate((k) => typeof k === "string" && k.startsWith("/api/claim"));
      toast.success(`Rechnung für ${monthLabel(c.month)} gespeichert`);
      setOpen(false);
    } catch (e) {
      toast.error("Hat nicht geklappt", { description: (e as Error).message });
    } finally {
      setBusy(false);
    }
  }

  async function view() {
    try {
      await openFile(`/api/receipts/${c.month}/file`);
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  const forecast =
    c.price.source === "vormonat" && c.price.from_month
      ? `Prognose mit dem Preis aus ${monthLabel(c.price.from_month)}`
      : c.price.source === "regulaer"
        ? "Prognose mit dem regulären Preis"
        : null;

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        {r ? (
          <Button
            variant="outline"
            size="sm"
            className={cn(
              ghost,
              "h-auto min-h-8 max-w-full py-1.5 text-left whitespace-normal sm:h-8 sm:py-0 sm:whitespace-nowrap",
            )}
          >
            <Receipt /> 25 % von {euro(c.price.cents)}
          </Button>
        ) : (
          <Button
            size="sm"
            className="h-auto min-h-8 max-w-full bg-gelb py-1.5 text-left whitespace-normal text-gelb-foreground hover:bg-gelb/90 sm:h-8 sm:py-0 sm:whitespace-nowrap"
            title={forecast ?? undefined}
          >
            <Upload /> {euro(c.price.cents)} · Prognose, Rechnung fehlt
          </Button>
        )}
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Rechnung {monthLabel(c.month)}</DialogTitle>
          <DialogDescription>
            Das Deutschland-Ticket hat keinen Preisaufdruck, deshalb geht die
            Rechnung mit dem Antrag raus. Der gezahlte Preis bestimmt die
            Obergrenze (25 %).
            {forecast && ` Bis dahin: ${forecast} (${euro(c.price.cents)}).`}
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4">
          {r && (
            <button
              type="button"
              onClick={view}
              className="flex w-full items-center gap-3 rounded-lg border px-3 py-2.5 text-left text-sm hover:bg-accent"
            >
              <FileText className="size-4 shrink-0 text-muted-foreground" />
              <span className="min-w-0 flex-1 truncate font-medium">
                {r.filename}
              </span>
              <span className="text-muted-foreground">ansehen</span>
            </button>
          )}
          <div className="space-y-1.5">
            <Label htmlFor="receipt-file">{r ? "Andere Datei" : "Datei"}</Label>
            <Input
              id="receipt-file"
              type="file"
              accept="application/pdf,image/jpeg,image/png,image/gif,image/tiff"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
            <p className="text-xs text-muted-foreground">
              PDF oder Bild, höchstens 5 MB
            </p>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="receipt-price">Gezahlter Preis</Label>
            <div className="relative">
              <Input
                id="receipt-price"
                inputMode="decimal"
                value={price}
                placeholder={(c.price.cents / 100).toFixed(2).replace(".", ",")}
                onChange={(e) => setPrice(e.target.value)}
                aria-invalid={!priceOk}
                className="pr-8"
              />
              <span className="pointer-events-none absolute inset-y-0 right-3 flex items-center text-sm text-muted-foreground">
                €
              </span>
            </div>
            <p className="text-xs text-muted-foreground">
              {r === null && empty
                ? `Leer lassen: es gilt der bisherige Preis von ${euro(c.price.cents)}${
                    c.price.from_month
                      ? ` (aus ${monthLabel(c.price.from_month)})`
                      : " (regulärer Preis)"
                  }. `
                : ""}
              {priceOk && `Obergrenze: ${euro(Math.floor(effective / 4))}`}
            </p>
          </div>
        </div>

        <DialogFooter>
          <Button
            onClick={save}
            disabled={busy || !priceOk || (!r && !file) || (!!r && !changed)}
          >
            {busy && <Loader2 className="animate-spin" />} Speichern
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Antrag ansehen und senden. Alles mit Profil entsteht hier im Browser (Profil muss entsperrt sein);
 *  „Bestätigen und senden“ lässt den Passkey genau diese Sendung signieren. */
function ClaimDialog({ claim: c }: { claim: Claim }) {
  const [open, setOpen] = React.useState(false);
  const profile = useUnlockedProfile();
  const unlocking = useUnlocking();
  const { mutate } = useSWRConfig();
  const [cc, setCc] = React.useState(true);
  const [busy, setBusy] = React.useState(false);
  const { data: state } = useSWR<ProfileState>(open ? "/api/profile" : null, {
    revalidateOnFocus: false,
  });
  const { data: b, error } = useSWR<BuiltClaim, Error>(
    open && profile && profileComplete(profile)
      ? ["claim-built", c.month, JSON.stringify(profile)]
      : null,
    () => buildClaim(c.month, profile!),
    { revalidateOnFocus: false },
  );

  async function send() {
    if (!b) return;
    setBusy(true);
    try {
      await sendClaim(b, cc);
      toast.success(`Antrag ${monthLabel(c.month)} ist verschickt`, {
        description: cc
          ? `Eine Kopie geht an ${b.replyTo}.`
          : `Antworten der Bahn kommen an ${b.replyTo}.`,
      });
      setOpen(false);
      mutate(`/api/claim?month=${c.month}`);
      mutate("/api/status"); // Karte „Ausstehender Antrag“ aktualisieren
    } catch (e) {
      const msg = passkeyError(e);
      if (msg) toast.error("Nicht verschickt", { description: msg });
    } finally {
      setBusy(false);
    }
  }

  const openBlob = (data: BlobPart, type: string) => {
    const url = URL.createObjectURL(new Blob([data], { type }));
    window.open(url, "_blank");
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button
          size="sm"
          className="h-auto min-h-8 max-w-full bg-gelb py-1.5 text-left whitespace-normal text-gelb-foreground hover:bg-gelb/90 sm:h-8 sm:py-0 sm:whitespace-nowrap"
        >
          <Mail /> {c.phase === "bereit" ? "Antrag senden" : "Antrag ansehen"}
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Antrag {monthLabel(c.month)}</DialogTitle>
          <DialogDescription>
            {c.sent_at
              ? `Verschickt am ${dateTime(c.sent_at)}`
              : b
                ? `An ${b.pkg.to}`
                : " "}
          </DialogDescription>
        </DialogHeader>
        {!profile ? (
          !state || unlocking ? (
            <Skeleton className="h-20 w-full" />
          ) : !state.profile ? (
            <div className="space-y-3 text-sm">
              <p>
                Für den Antrag braucht die Bahn Name, Adresse und IBAN. Die
                stehen in deinem Profil, das es noch nicht gibt.
              </p>
              <Button asChild>
                <Link href="/konto/">Profil anlegen</Link>
              </Button>
            </div>
          ) : (
            <div className="space-y-3 text-sm">
              <p>
                Der Antrag enthält dein Profil (Name, Adresse, IBAN). Es ist
                verschlüsselt; zum Ansehen bitte entsperren.
              </p>
              <UnlockControls state={state} />
            </div>
          )
        ) : !profileComplete(profile) ? (
          <div className="space-y-3 text-sm">
            <p>
              Im Profil fehlen noch Angaben für den Antrag (Name, Adresse, IBAN
              …).
            </p>
            <Button asChild>
              <Link href="/konto/">Profil ergänzen</Link>
            </Button>
          </div>
        ) : error ? (
          <p className="text-sm text-destructive">{error.message}</p>
        ) : !b ? (
          <Skeleton className="h-72 w-full" />
        ) : (
          <div className="space-y-3 text-sm">
            <p className="break-words">
              <span className="text-muted-foreground">Betreff:</span>{" "}
              <span className="font-medium">{b.subject}</span>
            </p>
            <div className="grid gap-1.5 sm:grid-cols-3">
              <FileButton
                label="EU-Formular"
                onClick={() => openBlob(b.pdf, "application/pdf")}
              />
              <FileButton
                label="Aufstellung"
                onClick={() => openBlob(b.appendix, "text/plain;charset=utf-8")}
              />
              {b.pkg.receipt ? (
                <FileButton
                  label="Rechnung"
                  onClick={() =>
                    openFile(`/api/receipts/${c.month}/file`).catch((e) =>
                      toast.error((e as Error).message),
                    )
                  }
                />
              ) : (
                <div className="flex items-center gap-2 rounded-lg border border-sev-2/40 px-3 py-2 text-sev-2">
                  <FileText className="size-4 shrink-0" />
                  <span className="font-medium">Rechnung fehlt noch</span>
                </div>
              )}
            </div>
            <pre className="max-h-[45vh] overflow-auto rounded-lg border bg-muted/50 p-4 font-sans text-sm leading-relaxed break-words whitespace-pre-wrap">
              {b.body}
            </pre>
            {c.phase === "bereit" && (
              <div className="space-y-3 border-t pt-3">
                <p className="text-muted-foreground">
                  Antworten der Bahn gehen an{" "}
                  <span className="font-medium text-foreground">
                    {b.replyTo}
                  </span>
                  .
                </p>
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={cc}
                    onChange={(e) => setCc(e.target.checked)}
                    className="size-4"
                  />
                  Kopie an mich (zeigt der Bahn, dass du selbst beteiligt bist,
                  und ist dein Nachweis)
                </label>
                <Button
                  onClick={send}
                  disabled={busy}
                  className="w-full sm:w-auto"
                >
                  {busy ? <Loader2 className="animate-spin" /> : <KeyRound />}{" "}
                  Bestätigen und senden
                </Button>
              </div>
            )}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

function FileButton({
  label,
  onClick,
}: {
  label: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex min-w-0 items-center gap-2 rounded-lg border px-3 py-2 text-left hover:bg-accent"
    >
      <FileText className="size-4 shrink-0 text-muted-foreground" />
      <span className="min-w-0 truncate font-medium">{label}</span>
    </button>
  );
}
