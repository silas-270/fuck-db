"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import useSWR, { useSWRConfig } from "swr";
import { toast } from "sonner";
import { ChevronLeft, Loader2 } from "lucide-react";

import {
  EMPTY_PROFILE,
  saveProfile,
  startProfile,
  type ProfileState,
} from "@/lib/profile";
import type { ProfileData } from "@/lib/vault";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { ProfileForm, RecoveryCode } from "@/components/profile-board";

/** Je Schritt eine Frage, jede für sich überspringbar */
const STEPS: { title: string; keys: (keyof ProfileData)[] }[] = [
  { title: "Wie heißt du?", keys: ["first_name", "last_name"] },
  { title: "Wo wohnst du?", keys: ["street", "zip", "city"] },
  { title: "Wohin soll die Bahn antworten?", keys: ["email"] },
  { title: "Welches Ticket hast du?", keys: ["contract_number"] },
  { title: "Wohin soll das Geld?", keys: ["iban", "account_holder"] },
];

/** Onboarding nach dem ersten Passkey: erst der Recovery-Code, dann Schritt für Schritt die Daten für den Antrag.
    Gespeichert wird am Ende alles, was da ist; den Rest ergänzt man auf der Konto-Seite. */
export default function WelcomePage() {
  const router = useRouter();
  const { mutate } = useSWRConfig();
  const { data: state, error } = useSWR<ProfileState, Error>("/api/profile", {
    revalidateOnFocus: false,
  });
  const [code, setCode] = React.useState<string | null>(null);
  const [startError, setStartError] = React.useState<string | null>(null);
  const [noted, setNoted] = React.useState(false);
  const [step, setStep] = React.useState(0); // 0 = Recovery-Code, danach STEPS
  const [entered, setEntered] = React.useState<ProfileData | null>(null);
  const [saving, setSaving] = React.useState(false);
  const started = React.useRef(false);
  const exists = !!state?.profile && code === null; // nur Ladeanzeige; umgeleitet wird im Effekt

  // Bisheriges Profil aus den Railway-Variablen (nur der erste Admin, einmalig). Vor dem Anlegen holen:
  // Der Server gibt es nur heraus, solange es noch kein verschlüsseltes Profil gibt.
  const { data: legacy, error: noLegacy } = useSWR<ProfileData>(
    state && !state.profile ? "/api/profile/legacy" : null,
    {
      shouldRetryOnError: false,
      revalidateOnFocus: false,
      revalidateIfStale: false,
    },
  );
  const legacyDone = legacy !== undefined || noLegacy !== undefined;

  // Profil (leer, nur mit Recovery-Code) einmal anlegen; gibt es schon eins, ist hier nichts zu tun
  React.useEffect(() => {
    if (!state) return;
    if (state.profile && !started.current) {
      router.replace("/konto/");
      return;
    }
    if (started.current || !legacyDone) return;
    started.current = true;
    startProfile().then(setCode, (e: Error) => setStartError(e.message));
  }, [state, router, legacyDone]);

  const data = entered ?? { ...EMPTY_PROFILE, ...legacy };

  async function next(d: ProfileData) {
    setEntered(d);
    if (step < STEPS.length) {
      setStep(step + 1);
      return;
    }
    if (Object.values(d).some((v) => v.trim())) {
      await saveProfile(d);
      toast.success("Profil gespeichert");
    }
    await mutate("/api/profile");
    router.replace("/");
  }

  /** Was in diesem Schritt schon getippt war, zählt nicht */
  async function skip() {
    if (saving) return;
    setSaving(true);
    try {
      await next(data);
    } catch (e) {
      toast.error("Nicht gespeichert", { description: (e as Error).message });
    } finally {
      setSaving(false);
    }
  }

  if (error || startError)
    return (
      <p className="text-sm text-destructive">{error?.message ?? startError}</p>
    );
  if (!state || exists || !code)
    return (
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="size-4 animate-spin" /> Einen Moment …
      </p>
    );

  const current = STEPS[step - 1];
  return (
    <div className="mx-auto max-w-md space-y-6">
      <div className="flex h-8 items-center gap-3">
        {step > 1 && (
          <Button
            variant="ghost"
            size="icon-sm"
            className="-ml-2 text-muted-foreground"
            onClick={() => setStep(step - 1)}
            aria-label="Zurück"
          >
            <ChevronLeft />
          </Button>
        )}
        <div
          role="img"
          aria-label={`Schritt ${step + 1} von ${STEPS.length + 1}`}
          className="flex flex-1 gap-1"
        >
          {[null, ...STEPS].map((_, i) => (
            <span
              key={i}
              className={cn(
                "h-1.5 flex-1 rounded-full",
                i <= step ? "bg-gelb" : "bg-muted",
              )}
            />
          ))}
        </div>
      </div>
      {!current ? (
        <section className="space-y-4">
          <h1 className="text-2xl font-semibold tracking-tight">
            Dein Recovery-Code
          </h1>
          <p className="text-sm text-pretty text-muted-foreground">
            Ist dein Passkey weg, kommst du nur hiermit wieder rein. Du siehst
            den Code nur jetzt.
          </p>
          <RecoveryCode code={code} noted={noted} onNoted={setNoted} />
          <Button disabled={!noted} onClick={() => setStep(1)}>
            Weiter
          </Button>
        </section>
      ) : (
        <section key={step} className="space-y-4">
          <h1 className="text-2xl font-semibold tracking-tight">
            {current.title}
          </h1>
          {step === 1 && (
            <p className="text-sm text-pretty text-muted-foreground">
              Nur für das Formular an die Bahn. Gespeichert wird verschlüsselt.
            </p>
          )}
          <ProfileForm
            keys={current.keys}
            initial={data}
            submitLabel={step === STEPS.length ? "Fertig" : "Weiter"}
            onSubmit={next}
            onCancel={skip}
            cancelLabel="Überspringen"
          />
        </section>
      )}
    </div>
  );
}
