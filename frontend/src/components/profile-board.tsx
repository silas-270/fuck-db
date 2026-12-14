"use client";

import * as React from "react";
import Link from "next/link";
import useSWR from "swr";
import { toast } from "sonner";
import { Check, Copy, KeyRound, Loader2, Lock, Pencil } from "lucide-react";

import { passkeyError, PrfUnsupported } from "@/lib/passkey";
import {
  addPasskeyKey,
  lock,
  profileComplete,
  passkeysWithoutKey,
  renewRecoveryCode,
  resetProfile,
  saveProfile,
  unlockWithPasskey,
  unlockWithRecovery,
  useUnlockedProfile,
  type ProfileState,
} from "@/lib/profile";
import { ibanValid, maskIban, type ProfileData } from "@/lib/vault";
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
  Notice,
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

  const locked = state?.profile && !profile;
  return (
    <>
      <Board
        title={
          <>
            Profil
            <span className="text-xs font-normal text-muted-foreground">
              {state?.profile
                ? "verschlüsselt, nur in deinem Browser lesbar"
                : "für den Antrag"}
            </span>
          </>
        }
        aside={
          profile &&
          !editing &&
          profileComplete(profile) && (
            <Button variant="ghost" size="sm" onClick={() => setEditing(true)}>
              <Pencil /> Bearbeiten
            </Button>
          )
        }
      >
        {error ? (
          <ErrorNotice error={error} onRetry={() => mutate()} />
        ) : !state ? (
          <BoardSkeleton rows={1} tile={false} />
        ) : !state.profile ? (
          <CreateProfile />
        ) : locked ? (
          <Unlock state={state} />
        ) : editing || !profileComplete(profile!) ? (
          <li className="px-4 py-4 sm:px-5">
            <ProfileForm
              initial={profile!}
              submitLabel="Speichern"
              onCancel={editing ? () => setEditing(false) : undefined}
              onSubmit={async (d) => {
                await saveProfile(d);
                setEditing(false);
                toast.success("Profil gespeichert");
              }}
            />
          </li>
        ) : (
          <Unlocked
            state={state}
            data={profile!}
            onNewCode={(c) => (setCode(c), mutate())}
            onChanged={() => mutate()}
          />
        )}
      </Board>
      <RecoveryCodeDialog code={code} onClose={() => setCode(null)} />
    </>
  );
}

function CreateProfile() {
  return (
    <Notice title="Noch kein Profil. Ohne Name, Adresse und IBAN kann kein Antrag rausgehen.">
      <Button className="mt-3" asChild>
        <Link href="/willkommen/">Profil anlegen</Link>
      </Button>
    </Notice>
  );
}

function Unlock({ state }: { state: ProfileState }) {
  return (
    <li className="flex flex-col gap-3 px-4 py-5 sm:px-5">
      <p className="flex items-center gap-2 text-sm">
        <Lock className="size-4 text-muted-foreground" /> Gesperrt. Nur dein
        Passkey oder dein Recovery-Code können es öffnen.
      </p>
      <UnlockControls state={state} />
      <ResetProfile />
    </li>
  );
}

/** Entsperren per Passkey oder Recovery-Code; auch im Antrag-Dialog */
export function UnlockControls({ state }: { state: ProfileState }) {
  const [busy, setBusy] = React.useState(false);
  const [withCode, setWithCode] = React.useState(!state.profile?.keys.length);
  const [code, setCode] = React.useState("");
  const [remember, setRemember] = React.useState(false);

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
    <div className="flex flex-wrap gap-2">
      <Button onClick={() => run(unlockWithPasskey)} disabled={busy}>
        {busy ? <Loader2 className="animate-spin" /> : <KeyRound />} Mit Passkey
        entsperren
      </Button>
      <Button variant="ghost" onClick={() => setWithCode(true)}>
        Recovery-Code eingeben
      </Button>
    </div>
  ) : (
    <form
      className="flex flex-wrap gap-2"
      aria-describedby="code-hint"
      onSubmit={(e) => {
        e.preventDefault();
        run(() => unlockWithRecovery(code, remember));
      }}
    >
      <Input
        value={code}
        onChange={(e) => setCode(e.target.value)}
        placeholder="XXXX-XXXX-…"
        aria-label="Recovery-Code"
        className="max-w-sm font-mono"
        autoComplete="off"
        spellCheck={false}
      />
      <Button type="submit" disabled={busy || !code.trim()}>
        {busy && <Loader2 className="animate-spin" />} Entsperren
      </Button>
      <label className="flex w-full items-start gap-2 text-sm">
        <input
          type="checkbox"
          checked={remember}
          onChange={(e) => setRemember(e.target.checked)}
          className="mt-0.5 size-4"
        />
        <RememberText />
      </label>
      <p id="code-hint" className="w-full text-xs text-muted-foreground">
        {state.profile?.keys.length
          ? "Der Recovery-Code aus dem Onboarding (XXXX-XXXX-…)."
          : "Dein Passkey kann das Profil nicht entsperren (z. B. Proton Pass kann das nicht). Dafür gibt es den Recovery-Code aus dem Onboarding (XXXX-XXXX-…)."}
      </p>
    </form>
  );
}

function Unlocked({
  state,
  data,
  onNewCode,
  onChanged,
}: {
  state: ProfileState;
  data: ProfileData;
  onNewCode: (code: string) => void;
  onChanged: () => void;
}) {
  const [showIban, setShowIban] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const missing = passkeysWithoutKey(state);
  const rows: [string, React.ReactNode][] = [
    ["Name", `${data.first_name} ${data.last_name}`],
    ["Adresse", `${data.street}, ${data.zip} ${data.city}`],
    ["E-Mail", data.email],
    ["Deutschlandticket", data.contract_number],
    [
      "IBAN",
      <button
        key="iban"
        className="font-mono hover:underline"
        onClick={() => setShowIban((s) => !s)}
        title="Anzeigen/verbergen"
      >
        {showIban ? data.iban : maskIban(data.iban)}
      </button>,
    ],
    ...(data.account_holder
      ? ([["Kontoinhaber", data.account_holder]] as [string, string][])
      : []),
  ];
  return (
    <>
      {rows.map(([k, v]) => (
        <BoardRow key={k} className="py-3">
          <span className="w-36 shrink-0 text-sm text-muted-foreground">
            {k}
          </span>
          <span className="min-w-0 break-words">{v}</span>
        </BoardRow>
      ))}
      <li className="flex flex-wrap gap-2 px-4 py-4 sm:px-5">
        {missing.length > 0 && (
          <Button
            variant="outline"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              try {
                await addPasskeyKey(missing);
                toast.success("Dieser Passkey entsperrt das Profil jetzt auch");
                onChanged();
              } catch (e) {
                fail(e);
              } finally {
                setBusy(false);
              }
            }}
          >
            <KeyRound /> Passkey zum Entsperren einrichten
          </Button>
        )}
        <Button
          variant="outline"
          disabled={busy}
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
          Neuer Recovery-Code
        </Button>
        <Button variant="ghost" onClick={lock}>
          <Lock /> Sperren
        </Button>
      </li>
    </>
  );
}

const FIELDS: {
  key: keyof ProfileData;
  label: string;
  auto?: string;
  optional?: boolean;
  wide?: boolean;
}[] = [
  { key: "first_name", label: "Vorname", auto: "given-name" },
  { key: "last_name", label: "Nachname", auto: "family-name" },
  {
    key: "street",
    label: "Straße und Hausnummer",
    auto: "street-address",
    wide: true,
  },
  { key: "zip", label: "PLZ", auto: "postal-code" },
  { key: "city", label: "Ort", auto: "address-level2" },
  {
    key: "email",
    label: "E-Mail (Antworten der Bahn)",
    auto: "email",
    wide: true,
  },
  {
    key: "contract_number",
    label: "Vertragsnummer Deutschlandticket",
    wide: true,
  },
  { key: "iban", label: "IBAN", wide: true },
  {
    key: "account_holder",
    label: "Kontoinhaber, falls nicht du",
    optional: true,
    wide: true,
  },
];

export function ProfileForm({
  initial,
  submitLabel,
  onSubmit,
  onCancel,
  cancelLabel = "Abbrechen",
  extra,
}: {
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
  const ibanBad = d.iban.trim() !== "" && !ibanValid(d.iban);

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
    <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
      {FIELDS.map((f) => (
        <div
          key={f.key}
          className={f.wide ? "grid gap-2 sm:col-span-2" : "grid gap-2"}
        >
          <Label htmlFor={f.key} className="text-sm font-medium">
            {f.label}
          </Label>
          <Input
            id={f.key}
            value={d[f.key]}
            onChange={(e) => setD({ ...d, [f.key]: e.target.value })}
            autoComplete={f.auto ?? "off"}
            required={!f.optional}
            type={f.key === "email" ? "email" : "text"}
            className={f.key === "iban" ? "font-mono" : undefined}
            aria-invalid={(f.key === "iban" && ibanBad) || undefined}
          />
          {f.key === "iban" && ibanBad && (
            <p className="text-xs text-destructive">
              Die Prüfziffer stimmt nicht. Bitte noch einmal abschreiben.
            </p>
          )}
        </div>
      ))}
      {error && (
        <p
          role="alert"
          className="rounded-lg bg-destructive/8 px-3 py-2 text-sm text-destructive sm:col-span-2"
        >
          {error}
        </p>
      )}
      {extra && <div className="sm:col-span-2">{extra}</div>}
      <div className="flex gap-2 sm:col-span-2">
        <Button type="submit" disabled={busy || ibanBad}>
          {busy && <Loader2 className="animate-spin" />} {submitLabel}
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
            Screenshot machen oder aufschreiben. Wenn dein Passkey weg ist,
            kommst du nur damit wieder an dein Konto und dein Profil. Er wird
            nicht noch einmal angezeigt.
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

/** Text fürs Häkchen „merken“ (Code-Entsperren und Onboarding) */
export function RememberText() {
  return (
    <span>
      Auf diesem Gerät entsperrt lassen
      <span className="block text-xs text-muted-foreground">
        Du musst hier dann keinen Code mehr eingeben. Weg beim Abmelden.
      </span>
    </span>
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
      <p className="rounded-lg bg-accent px-4 py-3 text-center font-mono text-lg tracking-wider select-all">
        {code.slice(0, 19)}
        <wbr />
        {code.slice(19)}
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
          className="size-4"
        />
        Ich habe den Code sicher aufbewahrt.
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
        <button className="self-start text-xs text-muted-foreground hover:text-foreground hover:underline">
          Beides weg? Profil neu eingeben
        </button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>Profil neu eingeben?</DialogTitle>
          <DialogDescription>
            Das verschlüsselte Profil wird gelöscht, danach legst du es neu an.
            Strecken und Verlauf bleiben.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Abbrechen</Button>
          </DialogClose>
          <Button
            variant="destructive"
            disabled={busy}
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
  const { data: state } = useSWR<ProfileState>("/api/profile", {
    revalidateOnFocus: false,
  });
  return { profile, hasProfile: state ? !!state.profile : undefined };
}
