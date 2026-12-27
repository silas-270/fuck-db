"use client";

import * as React from "react";
import Link from "next/link";
import useSWR, { useSWRConfig } from "swr";
import { toast } from "sonner";
import {
  ChevronLeft,
  ChevronRight,
  FileText,
  KeyRound,
  Mail,
  Upload,
  X,
} from "lucide-react";

import { api, openFile, uploadReceipt } from "@/lib/api";
import { buildClaim,
  printable, sendClaim, type BuiltClaim } from "@/lib/claim-package";
import { dateTime, dayMonth, euro, monthLabel, shiftMonth } from "@/lib/format";
import { passkeyError } from "@/lib/passkey";
import { maskIban } from "@/lib/vault";
import {
  profileComplete,
  useUnlockedProfile,
  useUnlocking,
  type ProfileState,
} from "@/lib/profile";
import { UnlockControls, useProfileSummary } from "@/components/profile-board";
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
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { Flip } from "@/components/board";
import { useStatus } from "@/components/app-shell";

/** Nur was Betrag, Leiste und Knöpfe nicht schon zeigen */
function stateText(c: Claim): string | null {
  switch (c.phase) {
    case "obergrenze":
      return `ab ${dayMonth(c.sendable_from)}`;
    case "gesendet":
      return "beantragt";
    case "verfallen":
      return "unter 4 €";
    case "verjaehrt":
      return "verjährt";
    default:
      return null;
  }
}

/** Leiste des Monats und darunter der älteste wartende Antrag. Ein Klick auf den öffnet gleich den nächsten Schritt. */
export function ClaimSection() {
  const { month, thisMonth, setMonth } = useMonth();
  const { data: status } = useStatus();
  const { data: c, error } = useSWR<Claim>(`/api/claim?month=${month}`, {
    keepPreviousData: true,
    refreshInterval: 60_000,
  });
  const [jump, setJump] = React.useState<string | null>(null); // Monat, dessen Schritt sich öffnen soll
  const pending = status?.pending_claims ?? [];
  const first = pending[0];
  const nav = (
    <MonthNav month={month} thisMonth={thisMonth} onChange={setMonth} />
  );
  return (
    <>
      {c ? (
        <ClaimMeterCard
          nav={nav}
          claim={c}
          stale={c.month !== month}
          autoOpen={jump === c.month}
          onClose={() => setJump(null)}
        />
      ) : error ? (
        // Blättern geht trotzdem; die Störung selbst zeigt die Tafel darunter
        <section className="on-ticket rounded-2xl bg-tafel px-4 py-1.5 sm:px-5">
          {nav}
        </section>
      ) : (
        <MeterSkeleton nav={nav} />
      )}
      <ProfileHint />
      {first && first.month !== month && (
        <PendingClaimBanner
          month={first.month}
          phase={first.phase}
          more={pending.length - 1}
          onClick={() => {
            setJump(first.month);
            setMonth(first.month);
          }}
        />
      )}
    </>
  );
}

/** Kopf des Dashboards: welcher Monat, und blättern */
export function MonthNav({
  month,
  thisMonth,
  onChange,
}: {
  month: string;
  thisMonth: string;
  onChange: (m: string) => void;
}) {
  const button =
    "text-tafel-foreground/70 hover:bg-tafel-foreground/10 hover:text-tafel-foreground";
  return (
    <div className="flex items-center justify-between">
      <h2 className="text-lg font-semibold">{monthLabel(month)}</h2>
      <div className="-mr-2 flex">
        <Button
          variant="ghost"
          size="icon-sm"
          className={button}
          onClick={() => onChange(shiftMonth(month, -1))}
          aria-label="Vormonat"
        >
          <ChevronLeft />
        </Button>
        <Button
          variant="ghost"
          size="icon-sm"
          className={button}
          onClick={() => onChange(shiftMonth(month, 1))}
          disabled={month >= thisMonth}
          aria-label="Folgemonat"
        >
          <ChevronRight />
        </Button>
      </div>
    </div>
  );
}

/** Fehlt fürs Beantragen noch etwas im Profil? Sonst nichts: Konto und Adresse zeigt die Bestätigung. */
function ProfileHint() {
  const { profile: p, hasProfile } = useProfileSummary();
  const missing =
    hasProfile === false
      ? "Profil anlegen"
      : p && !profileComplete(p)
        ? "Profil ergänzen"
        : null;
  if (!missing) return null;
  return (
    <p className="text-sm text-muted-foreground">
      Für den Antrag fehlt noch etwas:{" "}
      <Link href="/konto/" className="font-medium text-primary hover:underline">
        {missing}
      </Link>
    </p>
  );
}

type Step = "receipt" | "claim";

/** Was als Nächstes zu tun ist, wenn der Monat vorbei ist */
function nextStep(c: Claim | undefined): Step | null {
  if (c?.phase === "beleg_fehlt") return "receipt";
  if (c?.phase === "bereit") return "claim";
  return null;
}

/** Entschädigung des Monats: Betrag groß, darunter die Leiste in 1,50-€-Feldern mit Auszahlungsgrenze.
    Gelb ist höchstens ein Knopf: das, was gerade zu tun ist. */
export function ClaimMeterCard({
  claim: c,
  nav,
  stale = false,
  autoOpen = false,
  onClose,
}: {
  claim: Claim;
  /** Kopfzeile mit Monat und Pfeilen */
  nav?: React.ReactNode;
  stale?: boolean;
  /** den nächsten Schritt ohne Klick öffnen */
  autoOpen?: boolean;
  onClose?: () => void;
}) {
  const [chosen, setChosen] = React.useState<Step | null>(null);
  const step = chosen ?? (autoOpen ? nextStep(c) : null);
  const close = () => {
    setChosen(null);
    onClose?.();
  };

  const canUpload =
    !c.receipt && ["sammeln", "obergrenze", "beleg_fehlt"].includes(c.phase);
  const canClaim = c.phase === "bereit" || c.phase === "gesendet";
  const onlyReceipt = !!c.receipt && !canClaim;
  const state = stateText(c);

  return (
    <section
      className="on-ticket overflow-hidden rounded-2xl"
      aria-label={`Entschädigung ${monthLabel(c.month)}`}
    >
      {nav && <div className="cut-b bg-tafel-hi px-4 py-1.5 sm:px-5">{nav}</div>}
      <div className={cn("space-y-5 bg-tafel px-4 pt-5 pb-6 sm:px-5", nav && "cut-t")}>
      <div
        className={cn(
          "flex items-center justify-between gap-x-2 gap-y-3 transition-opacity sm:flex-nowrap",
          stale && "opacity-50",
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
            {state && ` · ${state}`}
          </span>
        </p>
        <div
          className={cn(
            "flex gap-2 empty:hidden *:flex-1 sm:w-auto sm:*:flex-none",
            // auf dem Handy volle Breite, außer es ist nur das Rechnungs-Feld: das passt neben den Betrag
            !onlyReceipt && "w-full",
          )}
        >
          {canUpload && (
            <Button
              variant="signal"
              size="default"
              onClick={() => setChosen("receipt")}
            >
              <Upload /> Rechnung hochladen
            </Button>
          )}
          {c.phase === "bereit" && (
            <Button
              variant="signal"
              size="default"
              onClick={() => setChosen("claim")}
            >
              <Mail /> {euro(c.payable_cents)} beantragen
            </Button>
          )}
          {c.phase === "gesendet" && (
            <Button
              variant="outline"
              size="default"
              className={ghost}
              onClick={() => setChosen("claim")}
            >
              <Mail /> Antrag ansehen
            </Button>
          )}
          {c.receipt && (
            <Button
              variant="outline"
              size="icon"
              className={cn(ghost, "flex-none!")}
              title="Rechnung bearbeiten"
              aria-label="Rechnung bearbeiten"
              onClick={() => setChosen("receipt")}
            >
              <FileText />
            </Button>
          )}
        </div>
      </div>

      <div className={cn("transition-opacity", stale && "opacity-50")}>
        <Bar c={c} />
      </div>
      </div>

      <ReceiptDialog
        claim={c}
        open={step === "receipt"}
        onClose={close}
        onSaved={(saved) => {
          // Monat vorbei und alles da: gleich weiter zum Senden
          if (nextStep(saved) === "claim") setChosen("claim");
          else {
            toast.success(`Rechnung für ${monthLabel(c.month)} gespeichert`);
            close();
          }
        }}
      />
      <ClaimDialog claim={c} open={step === "claim"} onClose={close} />
    </section>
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

export function MeterSkeleton({ nav }: { nav?: React.ReactNode }) {
  return (
    <div className="on-ticket overflow-hidden rounded-2xl">
      {nav && <div className="cut-b bg-tafel-hi px-4 py-1.5 sm:px-5">{nav}</div>}
      <div className={cn("space-y-5 bg-tafel px-4 pt-5 pb-6 sm:px-5", nav && "cut-t")}>
      <Skeleton className="h-10 w-56 bg-tafel-foreground/10 sm:h-12" />
      <Skeleton className="h-7 w-full bg-tafel-foreground/10" />
      </div>
    </div>
  );
}

const ghost =
  "bg-tafel-foreground/12 text-tafel-foreground hover:bg-tafel-foreground/20";

const RECEIPT_TYPES = [
  "application/pdf",
  "image/jpeg",
  "image/png",
  "image/gif",
  "image/tiff",
];
const RECEIPT_MAX = 5 * 1024 * 1024;

/** Rechnung des Monats: hochladen, Preis eintragen. Ohne Rechnung rechnet die Leiste mit einer Prognose. */
function ReceiptDialog({
  claim: c,
  open,
  onClose,
  onSaved,
}: {
  claim: Claim;
  open: boolean;
  onClose: () => void;
  onSaved: (claim: Claim | undefined) => void;
}) {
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
      const saved = await mutate<Claim>(`/api/claim?month=${c.month}`);
      mutate("/api/status"); // wartender Antrag: Rechnung ist jetzt da
      mutate((k) => typeof k === "string" && k.startsWith("/api/claim"));
      onSaved(saved);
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

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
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
    <div className="flex items-center gap-2 rounded-xl bg-field py-1.5 pr-1.5 pl-3.5">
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

/** Antrag bestätigen oder, wenn verschickt, ansehen. Alles mit Profil entsteht hier im Browser (Profil muss
 *  entsperrt sein); „Mit Passkey senden“ lässt den Passkey genau diese Sendung signieren. */
function ClaimDialog({
  claim: c,
  open,
  onClose,
}: {
  claim: Claim;
  open: boolean;
  onClose: () => void;
}) {
  const profile = useUnlockedProfile();
  const unlocking = useUnlocking();
  const { data: state } = useSWR<ProfileState>(open ? "/api/profile" : null, {
    revalidateOnFocus: false,
  });
  const { data: b, error } = useSWR<BuiltClaim, Error>(
    open && profile && profileComplete(profile)
      ? [
          "claim-built",
          c.month,
          c.payable_cents,
          c.receipt?.uploaded_at,
          JSON.stringify(profile),
        ]
      : null,
    () => buildClaim(c.month, profile!),
    { revalidateOnFocus: false },
  );

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>
            {c.sent_at
              ? `Antrag ${monthLabel(c.month)}`
              : `${euro(c.payable_cents)} beantragen`}
          </DialogTitle>
          <DialogDescription>
            {c.sent_at
              ? `Verschickt am ${dateTime(c.sent_at)}`
              : `${monthLabel(c.month)} · ${c.cases} ${c.cases === 1 ? "Fahrt" : "Fahrten"}`}
          </DialogDescription>
        </DialogHeader>
        <div className="min-w-0 space-y-4 text-sm">
          {!profile ? (
            !state || unlocking ? (
              <Skeleton className="h-20 w-full" />
            ) : !state.profile ? (
              <>
                <p>Dafür braucht die Bahn Name, Adresse und IBAN.</p>
                <Button asChild>
                  <Link href="/konto/">Profil anlegen</Link>
                </Button>
              </>
            ) : (
              <>
                <p>Dein Profil ist verschlüsselt. Bitte einmal entsperren.</p>
                <UnlockControls state={state} />
              </>
            )
          ) : !profileComplete(profile) ? (
            <>
              <p>Im Profil fehlen noch Angaben.</p>
              <Button asChild>
                <Link href="/konto/">Profil ergänzen</Link>
              </Button>
            </>
          ) : error ? (
            <FormError>{error.message}</FormError>
          ) : !b ? (
            <Skeleton className="h-40 w-full" />
          ) : c.phase === "bereit" ? (
            <ConfirmClaim
              claim={c}
              built={b}
              iban={profile.iban}
              onSent={onClose}
            />
          ) : (
            <ClaimDetails month={c.month} built={b} />
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}

/** Das Wichtigste vor dem Senden; Brief, Anhänge und Kopie liegen hinter einer Zeile */
function ConfirmClaim({
  claim: c,
  built: b,
  iban,
  onSent,
}: {
  claim: Claim;
  built: BuiltClaim;
  iban: string;
  onSent: () => void;
}) {
  const { mutate } = useSWRConfig();
  const [cc, setCc] = React.useState(true);
  const [details, setDetails] = React.useState(false);
  const [busy, setBusy] = React.useState(false);

  async function send() {
    setBusy(true);
    try {
      await sendClaim(b, cc);
      toast.success(`Antrag ${monthLabel(c.month)} ist verschickt`, {
        description: cc
          ? `Eine Kopie geht an ${b.replyTo}.`
          : `Antworten der Bahn kommen an ${b.replyTo}.`,
      });
      onSent();
      mutate(`/api/claim?month=${c.month}`);
      mutate("/api/status"); // Banner „Ausstehender Antrag“ aktualisieren
    } catch (e) {
      const msg = passkeyError(e);
      if (msg) toast.error("Nicht verschickt", { description: msg });
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <dl className="divide-y divide-foreground/8 rounded-xl bg-field px-3.5">
        {[
          ["Auszahlung auf", maskIban(iban)],
          ["Antwort an", b.replyTo],
        ].map(([label, value]) => (
          <div key={label} className="flex justify-between gap-4 py-2.5">
            <dt className="shrink-0 text-muted-foreground">{label}</dt>
            <dd className="min-w-0 truncate font-medium" title={value}>
              {value}
            </dd>
          </div>
        ))}
      </dl>
      <button
        type="button"
        aria-expanded={details}
        onClick={() => setDetails(!details)}
        className="flex items-center min-h-11 gap-1 rounded-md text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring"
      >
        Antrag und Anhänge ansehen
        <ChevronRight
          className={cn("size-4 transition-transform", details && "rotate-90")}
        />
      </button>
      {details && (
        <>
          <ClaimDetails month={c.month} built={b} />
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={cc}
              onChange={(e) => setCc(e.target.checked)}
              className="size-4 accent-primary dark:scheme-dark"
            />
            Kopie an mich
          </label>
        </>
      )}
      <Button onClick={send} busy={busy} className="w-full">
        <KeyRound /> Mit Passkey senden
      </Button>
    </>
  );
}

/** Was die Bahn bekommt: Anhänge und Brief */
function ClaimDetails({
  month,
  built: b,
}: {
  month: string;
  built: BuiltClaim;
}) {
  const openBlob = (data: BlobPart, type: string) => {
    const url = URL.createObjectURL(new Blob([data], { type }));
    window.open(url, "_blank");
  };
  return (
    <div className="space-y-3">
      <div className="grid gap-1.5 sm:grid-cols-2">
        <FileButton
          label="Formular"
          onClick={() => openBlob(b.pdf, "application/pdf")}
        />
        <FileButton
          label="Fahrten"
          onClick={() => openBlob(b.appendix, "text/plain;charset=utf-8")}
        />
        <FileButton
          label="Alles drucken"
          onClick={async () => {
            try {
              openBlob(await printable(b), "application/pdf");
            } catch (e) {
              toast.error((e as Error).message);
            }
          }}
        />
        {b.pkg.receipt && (
          <FileButton
            label="Rechnung"
            onClick={() =>
              openFile(`/api/receipts/${month}/file`).catch((e) =>
                toast.error((e as Error).message),
              )
            }
          />
        )}
      </div>
      <div className="max-h-[35vh] space-y-3 overflow-auto rounded-xl bg-field p-3.5 leading-relaxed">
        <p className="text-muted-foreground break-words">
          An {b.pkg.to}
          <br />
          {b.subject}
        </p>
        <p className="break-words whitespace-pre-wrap">{b.body}</p>
      </div>
    </div>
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
      className="flex min-w-0 items-center gap-2 rounded-xl bg-field px-3.5 py-3 text-left hover:bg-secondary"
    >
      <FileText className="size-4 shrink-0 text-muted-foreground" />
      <span className="min-w-0 truncate font-medium">{label}</span>
    </button>
  );
}
