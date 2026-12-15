"use client";

import * as React from "react";
import Link from "next/link";
import useSWR, { useSWRConfig } from "swr";
import { toast } from "sonner";
import {
  FileText,
  KeyRound,
  Mail,
  Upload,
  X,
} from "lucide-react";

import { api, openFile, uploadReceipt } from "@/lib/api";
import { buildClaim, sendClaim, type BuiltClaim } from "@/lib/claim-package";
import { dateTime, dayMonth, euro, monthLabel } from "@/lib/format";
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
import { Banner, FormError } from "@/components/banner";
import { Button } from "@/components/ui/button";
import { FileDrop } from "@/components/ui/file-drop";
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

/** Nur was Betrag, Leiste und Knöpfe nicht schon zeigen */
const STATE: Partial<Record<Claim["phase"], string>> = {
  gesendet: "beantragt",
  verfallen: "unter 4 €",
  verjaehrt: "verjährt",
};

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
  const onlyReceipt = !!c.receipt && !c.prepared;
  return (
    <section
      className={cn(
        "space-y-5 rounded-xl bg-tafel px-5 py-5 text-tafel-foreground transition-opacity sm:px-6",
        stale && "opacity-50",
      )}
      aria-label={`Entschädigung ${monthLabel(c.month)}`}
    >
      <div
        className={cn(
          "flex items-center justify-between gap-x-2 gap-y-3 sm:flex-nowrap",
          !onlyReceipt && "flex-wrap",
        )}
      >
        <p className="flex flex-wrap items-baseline gap-x-2">
          <Flip
            value={euro(c.payable_cents)}
            className="text-4xl font-bold tracking-tight text-gelb sm:text-5xl"
          />
          <span className="text-base text-tafel-foreground/60 sm:text-lg">
            / {euro(c.cap_cents)}
            {STATE[c.phase] && ` · ${STATE[c.phase]}`}
          </span>
        </p>
        <div
          className={cn(
            "flex flex-wrap gap-2 empty:hidden *:flex-1 sm:w-auto sm:*:flex-none",
            // auf dem Handy volle Breite, außer es ist nur das Rechnungs-Feld: das passt neben den Betrag
            !onlyReceipt && "w-full",
          )}
        >
          {/* Rechnung da: ihr Feld steht ganz rechts. Fehlt sie: Hochladen zuerst, außer es ist verjährt */}
          {!c.receipt && c.phase !== "verjaehrt" && <ReceiptDialog claim={c} />}
          {c.prepared && <ClaimDialog claim={c} />}
          {c.receipt && <ReceiptDialog claim={c} />}
        </div>
      </div>

      <Bar c={c} />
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
  onClick: () => void;
}) {
  return (
    <Banner
      tone="signal"
      icon={Mail}
      title="Ausstehender Antrag"
      onClick={onClick}
    >
      {monthLabel(month)} ·{" "}
      {phase === "bereit" ? "bereit zum Senden" : "Rechnung fehlt"}
      {more > 0 && ` · ${more} weitere${more === 1 ? "r" : ""}`}
    </Banner>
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
    <div
      className="relative"
      title={
        c.min_for_due !== null
          ? `Strich: über ${euro(c.bagatelle_cents)} wird ausgezahlt`
          : undefined
      }
    >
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
  );
}

export function MeterSkeleton() {
  return (
    <div
      className="space-y-5 rounded-xl bg-tafel px-5 py-5 sm:px-6"
      aria-hidden
    >
      <Skeleton className="h-10 w-56 bg-tafel-foreground/10 sm:h-12" />
      <Skeleton className="h-7 w-full bg-tafel-foreground/10" />
    </div>
  );
}

const ghost =
  "border-tafel-foreground/25 bg-transparent text-tafel-foreground hover:bg-tafel-foreground/10 hover:text-tafel-foreground";

const RECEIPT_TYPES = [
  "application/pdf",
  "image/jpeg",
  "image/png",
  "image/gif",
  "image/tiff",
];
const RECEIPT_MAX = 5 * 1024 * 1024;

/** Rechnung des Monats: hochladen, Preis eintragen. Ohne Rechnung rechnet die Leiste mit einer Prognose. */
function ReceiptDialog({ claim: c }: { claim: Claim }) {
  const [open, setOpen] = React.useState(false);
  const [file, setFile] = React.useState<File | null>(null);
  const [fileError, setFileError] = React.useState<string | null>(null);
  const [replacing, setReplacing] = React.useState(false);
  const [price, setPrice] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const { mutate } = useSWRConfig();
  const r = c.receipt;
  const known = c.price.cents;

  React.useEffect(() => {
    if (open) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setFile(null);
      setFileError(null);
      setReplacing(false);
      // Preis der Rechnung, sonst der bisherige als Vorschlag
      setPrice(
        ((r?.price_cents ?? known) / 100).toFixed(2).replace(".", ","),
      );
    }
  }, [open, r, known]);

  function pick(f: File) {
    const problem = !RECEIPT_TYPES.includes(f.type)
      ? "Nur PDF oder Bild"
      : f.size > RECEIPT_MAX
        ? "Datei ist größer als 5 MB"
        : null;
    setFileError(problem);
    if (!problem) setFile(f);
  }

  const cents = Math.round(
    Number(price.replace(/\s|€/g, "").replace(",", ".")) * 100,
  );
  const priceOk = Number.isFinite(cents) && cents >= 100 && cents <= 20_000;
  const changed = file !== null || (r !== null && cents !== r.price_cents);

  async function save() {
    setBusy(true);
    try {
      if (file) await uploadReceipt(c.month, file, cents);
      else
        await api(`/api/receipts/${c.month}/price`, {
          method: "POST",
          body: JSON.stringify({ price_cents: cents }),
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
            size="icon-sm"
            className={cn(ghost, "flex-none!")}
            title="Rechnung bearbeiten"
            aria-label="Rechnung bearbeiten"
          >
            <FileText />
          </Button>
        ) : (
          <Button
            variant="signal"
            size="sm"
            title={forecast ?? undefined}
          >
            <Upload /> Rechnung hochladen
          </Button>
        )}
      </DialogTrigger>
      <DialogContent className="sm:max-w-sm" aria-describedby={undefined}>
        <DialogHeader>
          <DialogTitle>Rechnung {monthLabel(c.month)}</DialogTitle>
        </DialogHeader>

        <div className="min-w-0 space-y-4">
          <div className="space-y-2">
            {file ? (
              <FileRow name={file.name}>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  aria-label="Datei entfernen"
                  onClick={() => setFile(null)}
                >
                  <X />
                </Button>
              </FileRow>
            ) : r && !replacing ? (
              <FileRow name={r.filename} onOpen={view}>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setReplacing(true)}
                >
                  Ersetzen
                </Button>
              </FileRow>
            ) : (
              <FileDrop
                accept={RECEIPT_TYPES.join(",")}
                label="Datei auswählen"
                hint="PDF oder Bild, bis 5 MB"
                onFile={pick}
              />
            )}
            {fileError && <FormError>{fileError}</FormError>}
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="receipt-price">Gezahlter Preis</Label>
            <div className="relative">
              <Input
                id="receipt-price"
                inputMode="decimal"
                value={price}
                onChange={(e) => setPrice(e.target.value)}
                aria-invalid={!priceOk}
                className="pr-8"
              />
              <span className="pointer-events-none absolute inset-y-0 right-3 flex items-center text-sm text-muted-foreground">
                €
              </span>
            </div>
          </div>
        </div>

        <DialogFooter>
          <Button
            onClick={save}
            busy={busy}
            disabled={!priceOk || (!r && !file) || (!!r && !changed)}
          >
            Speichern
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Gewählte oder gespeicherte Datei; mit onOpen lässt sie sich ansehen */
function FileRow({
  name,
  onOpen,
  children,
}: {
  name: string;
  onOpen?: () => void;
  children: React.ReactNode;
}) {
  const label = (
    <>
      <FileText className="size-4 shrink-0 text-muted-foreground" />
      <span className="min-w-0 truncate">{name}</span>
    </>
  );
  const cls =
    "flex min-w-0 flex-1 items-center gap-2.5 text-left text-sm font-medium";
  return (
    <div className="flex items-center gap-2 rounded-lg border bg-card py-2 pr-2 pl-3">
      {onOpen ? (
        <button
          type="button"
          onClick={onOpen}
          title="Ansehen"
          className={cn(cls, "underline-offset-4 hover:underline")}
        >
          {label}
        </button>
      ) : (
        <span className={cls}>{label}</span>
      )}
      {children}
    </div>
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
        {/* ohne Rechnung ist Hochladen der nächste Schritt, der Antrag tritt zurück */}
        <Button
          variant={c.receipt ? "signal" : "outline"}
          size="sm"
          className={c.receipt ? undefined : ghost}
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
                ? `An ${b.pkg.to}${c.phase === "obergrenze" ? ` · sendbar ab ${dayMonth(c.sendable_from)}` : ""}`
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
                  busy={busy}
                  className="w-full sm:w-auto"
                >
                  <KeyRound /> Bestätigen und senden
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
