"use client";

import * as React from "react";
import Link from "next/link";
import useSWR from "swr";
import { toast } from "sonner";
import { Check, Copy, KeyRound, Pencil } from "lucide-react";

import { passkeyError, PrfUnsupported } from "@/lib/passkey";
import {
  profileComplete,
  renewRecoveryCode,
  resetProfile,
  saveProfile,
  unlockWithPasskey,
  unlockWithRecovery,
  useUnlockedProfile,
  useUnlocking,
  type ProfileState,
} from "@/lib/profile";
import { ibanValid, maskIban, type ProfileData } from "@/lib/vault";
import { cn } from "@/lib/utils";
import { FormError } from "@/components/banner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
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
import {
  Board,
  BoardRow,
  BoardSkeleton,
  ErrorNotice,
} from "@/components/board";

/** Fehler eines Passkey-Dialogs als Toast; Abbrechen ist kein Fehler */
function fail(e: unknown) {
  const msg = passkeyError(e);
  if (msg) toast.error(msg);
}

export function ProfileBoard() {
  const { data: state, error, mutate } = useSWR<ProfileState>("/api/profile");
  const profile = useUnlockedProfile();
  const [editing, setEditing] = React.useState(false);
  const [code, setCode] = React.useState<string | null>(null); // frisch erzeugter Recovery-Code

  const unlocking = useUnlocking();
  const locked = state?.profile && !profile;
  return (
    <>
      <Board
        title="Profil"
        aside={
          profile &&
          !editing &&
          (profileComplete(profile) ? (
            <Button
              variant="outline"
              size="icon-sm"
              onClick={() => setEditing(true)}
              title="Bearbeiten"
              aria-label="Profil bearbeiten"
            >
              <Pencil />
            </Button>
          ) : (
            <Button size="sm" onClick={() => setEditing(true)}>
              Ergänzen
            </Button>
          ))
        }
      >
        {error ? (
          <ErrorNotice error={error} onRetry={() => mutate()} />
        ) : !state ? (
          <BoardSkeleton rows={1} tile={false} />
        ) : !state.profile ? (
          <CreateProfile />
        ) : locked && unlocking ? (
          <BoardSkeleton rows={1} tile={false} />
        ) : locked ? (
          <Unlock state={state} />
        ) : editing ? (
          <li className="px-4 py-4 sm:px-5">
            <ProfileForm
              initial={profile!}
              submitLabel="Speichern"
              onCancel={() => setEditing(false)}
              onSubmit={async (d) => {
                await saveProfile(d);
                setEditing(false);
                toast.success("Profil gespeichert");
              }}
            />
          </li>
        ) : (
          <ProfileRows
            data={profile!}
            onNewCode={(c) => (setCode(c), mutate())}
          />
        )}
      </Board>
      <RecoveryCodeDialog code={code} onClose={() => setCode(null)} />
    </>
  );
}

export function CreateProfile() {
  return (
    <li className="flex items-center justify-between gap-3 px-4 py-4 text-sm sm:px-5">
      Noch kein Profil
      <Button asChild>
        <Link href="/willkommen/">Profil anlegen</Link>
      </Button>
    </li>
  );
}

export function Unlock({ state }: { state: ProfileState }) {
  return (
    <li className="px-4 py-4 sm:px-5">
      <UnlockControls state={state} lost={<ResetProfile />} />
    </li>
  );
}

/** Entsperren per Passkey oder Recovery-Code; auch im Antrag-Dialog */
export function UnlockControls({
  state,
  lost,
}: {
  state: ProfileState;
  lost?: React.ReactNode; // Ausweg unter dem Code-Feld, wenn auch der Code weg ist
}) {
  const [busy, setBusy] = React.useState(false);
  const [withCode, setWithCode] = React.useState(!state.profile?.keys.length);
  const [code, setCode] = React.useState("");

  async function run(f: () => Promise<void>) {
    setBusy(true);
    try {
      await f();
    } catch (e) {
      if (e instanceof PrfUnsupported) setWithCode(true);
      fail(e);
    } finally {
      setBusy(false);
    }
  }

  return !withCode ? (
    <div className="flex flex-col gap-2 sm:flex-row">
      <Button onClick={() => run(unlockWithPasskey)} busy={busy}>
        <KeyRound /> Mit Passkey entsperren
      </Button>
      <Button variant="ghost" onClick={() => setWithCode(true)}>
        Mit Recovery-Code
      </Button>
    </div>
  ) : (
    <form
      className="flex flex-wrap gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        run(() => unlockWithRecovery(code));
      }}
    >
      <Input
        value={code}
        onChange={(e) => setCode(e.target.value)}
        placeholder="Recovery-Code"
        aria-label="Recovery-Code"
        className="max-w-sm min-w-0 flex-1"
        autoComplete="off"
        spellCheck={false}
      />
      <Button type="submit" busy={busy} disabled={!code.trim()}>
        Entsperren
      </Button>
      {lost && <div className="w-full">{lost}</div>}
    </form>
  );
}

/** Profil zum Ansehen; was im Onboarding übersprungen wurde, steht als „fehlt“ da */
export function ProfileRows({
  data,
  onNewCode,
}: {
  data: ProfileData;
  onNewCode: (code: string) => void;
}) {
  const [showIban, setShowIban] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const rows: [string, React.ReactNode][] = [
    ["Name", `${data.first_name} ${data.last_name}`.trim()],
    [
      "Adresse",
      [data.street, `${data.zip}\u00a0${data.city}`.trim()]
        .filter(Boolean)
        .join(", "),
    ],
    ["E-Mail", data.email],
    ["Ticket", data.contract_number],
    [
      "IBAN",
      data.iban && (
        <button
          key="iban"
          className="hover:underline"
          onClick={() => setShowIban((s) => !s)}
          title="Anzeigen/verbergen"
        >
          {showIban ? data.iban : maskIban(data.iban)}
        </button>
      ),
    ],
    ...(data.account_holder
      ? ([["Kontoinhaber", data.account_holder]] as [string, string][])
      : []),
  ];
  return (
    <>
      {rows.map(([k, v]) => (
        <BoardRow key={k} className="py-3">
          <RowLabel>{k}</RowLabel>
          {v ? (
            <span className="min-w-0 break-words">{v}</span>
          ) : (
            <span className="text-muted-foreground">fehlt</span>
          )}
        </BoardRow>
      ))}
      <BoardRow className="py-3">
        <RowLabel>Recovery-Code</RowLabel>
        <Button
          variant="outline"
          size="sm"
          busy={busy}
          onClick={async () => {
            setBusy(true);
            try {
              onNewCode(await renewRecoveryCode());
            } catch (e) {
              fail(e);
            } finally {
              setBusy(false);
            }
          }}
        >
          Neu erstellen
        </Button>
      </BoardRow>
    </>
  );
}

function RowLabel({ children }: { children: React.ReactNode }) {
  return (
    <span className="w-28 shrink-0 text-sm text-muted-foreground sm:w-36">
      {children}
    </span>
  );
}

// Breite in Sechsteln: erst auf dem Handy, dann ab sm
const FIELDS: {
  key: keyof ProfileData;
  label: string;
  span: string;
  auto?: string;
  optional?: boolean;
}[] = [
  {
    key: "first_name",
    label: "Vorname",
    span: "col-span-3",
    auto: "given-name",
  },
  {
    key: "last_name",
    label: "Nachname",
    span: "col-span-3",
    auto: "family-name",
  },
  {
    key: "street",
    label: "Straße und Hausnummer",
    span: "col-span-6",
    auto: "street-address",
  },
  { key: "zip", label: "PLZ", span: "col-span-2", auto: "postal-code" },
  { key: "city", label: "Ort", span: "col-span-4", auto: "address-level2" },
  {
    key: "email",
    label: "E-Mail",
    span: "col-span-6 sm:col-span-3",
    auto: "email",
  },
  {
    key: "contract_number",
    label: "Vertragsnummer Deutschlandticket",
    span: "col-span-6 sm:col-span-3",
  },
  { key: "iban", label: "IBAN", span: "col-span-6 sm:col-span-3" },
  {
    key: "account_holder",
    label: "Kontoinhaber, falls nicht du",
    span: "col-span-6 sm:col-span-3",
    optional: true,
  },
];

/** Ohne `keys` alle Felder, und gespeichert wird, was da ist. Mit `keys` ein Schritt des Onboardings: nur diese
    Felder, die dann auch ausgefüllt sein müssen (sonst überspringt man ihn). */
export function ProfileForm({
  keys,
  initial,
  submitLabel,
  onSubmit,
  onCancel,
  cancelLabel = "Abbrechen",
  extra,
}: {
  keys?: (keyof ProfileData)[];
  initial: ProfileData;
  submitLabel: string;
  onSubmit: (d: ProfileData) => Promise<void>;
  onCancel?: () => void;
  cancelLabel?: string;
  extra?: React.ReactNode; // über den Knöpfen
}) {
  const [d, setD] = React.useState(initial);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [typing, setTyping] = React.useState<string | null>(null); // Feld mit Fokus
  const ibanBad = d.iban.trim() !== "" && !ibanValid(d.iban);
  const showIbanBad = ibanBad && typing !== "iban"; // nicht schon beim ersten Zeichen

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const clean = Object.fromEntries(
      Object.entries(d).map(([k, v]) => [k, v.trim()]),
    ) as ProfileData;
    clean.iban = clean.iban.replace(/\s/g, "").toUpperCase();
    try {
      await onSubmit(clean);
    } catch (err) {
      const msg = passkeyError(err);
      if (msg) setError(msg);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      onSubmit={submit}
      className="grid grid-cols-6 gap-x-3 gap-y-4 sm:gap-x-4"
    >
      {FIELDS.filter((f) => !keys || keys.includes(f.key)).map((f) => (
        <div
          key={f.key}
          className={cn(
            "grid content-start gap-2",
            f.span,
            keys && f.span.includes("sm:") && "sm:col-span-6", // im Schritt: ganze Breite
          )}
        >
          <Label htmlFor={f.key} className="text-sm font-medium">
            {f.label}
          </Label>
          <Input
            id={f.key}
            value={d[f.key]}
            onChange={(e) => setD({ ...d, [f.key]: e.target.value })}
            autoComplete={f.auto ?? "off"}
            required={!!keys && !f.optional}
            autoFocus={f.key === keys?.[0]}
            type={f.key === "email" ? "email" : "text"}
            onFocus={() => setTyping(f.key)}
            onBlur={() => setTyping(null)}
            aria-invalid={(f.key === "iban" && showIbanBad) || undefined}
          />
          {f.key === "iban" && showIbanBad && (
            <p className="text-xs text-destructive">IBAN stimmt nicht</p>
          )}
        </div>
      ))}
      {error && <FormError className="col-span-6">{error}</FormError>}
      {extra && <div className="col-span-6">{extra}</div>}
      <div className="col-span-6 flex gap-2">
        <Button type="submit" busy={busy} disabled={ibanBad}>
          {submitLabel}
        </Button>
        {onCancel && (
          <Button type="button" variant="ghost" onClick={onCancel}>
            {cancelLabel}
          </Button>
        )}
      </div>
    </form>
  );
}

/** Der Recovery-Code wird genau einmal gezeigt. */
function RecoveryCodeDialog({
  code,
  onClose,
}: {
  code: string | null;
  onClose: () => void;
}) {
  const [noted, setNoted] = React.useState(false);
  return (
    <Dialog
      open={!!code}
      onOpenChange={(o) => {
        if (!o && noted) {
          onClose();
          setNoted(false);
        }
      }}
    >
      <DialogContent
        className="sm:max-w-md"
        onInteractOutside={(e) => e.preventDefault()}
      >
        <DialogHeader>
          <DialogTitle>Dein Recovery-Code</DialogTitle>
          <DialogDescription>
            Ist dein Passkey weg, kommst du nur hiermit wieder rein. Du siehst
            den Code nur jetzt.
          </DialogDescription>
        </DialogHeader>
        <RecoveryCode code={code ?? ""} noted={noted} onNoted={setNoted} />
        <DialogFooter>
          <DialogClose asChild>
            <Button disabled={!noted}>Fertig</Button>
          </DialogClose>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Code groß, Kopieren, Häkchen „aufbewahrt“ (Dialog und Onboarding) */
export function RecoveryCode({
  code,
  noted,
  onNoted,
}: {
  code: string;
  noted: boolean;
  onNoted: (v: boolean) => void;
}) {
  const [copied, setCopied] = React.useState(false);
  return (
    <div className="grid gap-3">
      <p className="rounded-lg bg-accent px-4 py-3 text-center text-lg font-semibold tracking-wider select-all">
        {/* auf dem Handy zwei Zeilen, Umbruch nur zwischen den Gruppen */}
        <span className="whitespace-nowrap">{code.slice(0, 20)}</span>
        <wbr />
        <span className="whitespace-nowrap">{code.slice(20)}</span>
      </p>
      <Button
        variant="outline"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(code);
            setCopied(true);
          } catch {
            toast.error("Kopieren ging nicht, bitte abschreiben.");
          }
        }}
      >
        {copied ? <Check /> : <Copy />} {copied ? "Kopiert" : "Kopieren"}
      </Button>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={noted}
          onChange={(e) => onNoted(e.target.checked)}
          className="size-4 accent-primary dark:scheme-dark"
        />
        Sicher aufbewahrt
      </label>
    </div>
  );
}

/** Passkey kann nicht entsperren und Recovery-Code ist weg: Profil löschen und neu eingeben. */
function ResetProfile() {
  const [busy, setBusy] = React.useState(false);
  const { mutate } = useSWR<ProfileState>("/api/profile");
  return (
    <Dialog>
      <DialogTrigger asChild>
        <button
          type="button"
          className="text-sm text-muted-foreground hover:text-foreground hover:underline"
        >
          Code auch weg?
        </button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>Profil neu eingeben?</DialogTitle>
          <DialogDescription>
            Dein gespeichertes Profil wird gelöscht. Strecken und Fahrten
            bleiben.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Abbrechen</Button>
          </DialogClose>
          <Button
            variant="destructive"
            busy={busy}
            onClick={async () => {
              setBusy(true);
              try {
                await resetProfile();
                await mutate();
              } catch (e) {
                toast.error((e as Error).message);
              } finally {
                setBusy(false);
              }
            }}
          >
            Löschen und neu anlegen
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Kurzform fürs Antragsformular: für wen, oder Hinweis zum Entsperren */
export function useProfileSummary() {
  const profile = useUnlockedProfile();
  const unlocking = useUnlocking();
  const { data: state } = useSWR<ProfileState>("/api/profile", {
    revalidateOnFocus: false,
  });
  // undefined = noch unklar (lädt oder entsperrt gerade): dann nichts anzeigen
  return {
    profile,
    hasProfile: state && !unlocking ? !!state.profile : undefined,
  };
}
