"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import useSWR, { useSWRConfig } from "swr";
import { toast } from "sonner";
import { Loader2 } from "lucide-react";

import { passkeyError } from "@/lib/passkey";
import {
  bindPasskey,
  rememberOnDevice,
  EMPTY_PROFILE,
  saveProfile,
  startProfile,
  type ProfileState,
} from "@/lib/profile";
import type { ProfileData } from "@/lib/vault";
import { Button } from "@/components/ui/button";
import {
  ProfileForm,
  RecoveryCode,
  RememberText,
} from "@/components/profile-board";

/** Onboarding nach dem ersten Passkey: erst der Recovery-Code, dann die Daten für den Antrag (überspringbar). */
export default function WelcomePage() {
  const router = useRouter();
  const { mutate } = useSWRConfig();
  const { data: state, error } = useSWR<ProfileState, Error>("/api/profile", {
    revalidateOnFocus: false,
  });
  const [code, setCode] = React.useState<string | null>(null);
  const [startError, setStartError] = React.useState<string | null>(null);
  const [noted, setNoted] = React.useState(false);
  const [remember, setRemember] = React.useState(false);
  const [step, setStep] = React.useState<"code" | "data">("code");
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

  async function finish(data: ProfileData | null) {
    if (remember) await rememberOnDevice();
    if (data) {
      await saveProfile(data);
      try {
        const r = await bindPasskey();
        if (r === "no-prf")
          toast.info("Dein Passkey kann das Profil nicht entsperren", {
            description: "Entsperren geht dann mit dem Recovery-Code.",
          });
      } catch (e) {
        const msg = passkeyError(e);
        if (msg) toast.error(msg);
      }
      toast.success("Profil gespeichert");
    }
    await mutate("/api/profile");
    router.replace("/");
  }

  if (error || startError)
    return (
      <p className="text-sm text-destructive">{error?.message ?? startError}</p>
    );
  if (!state || exists || (step === "code" && !code))
    return (
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="size-4 animate-spin" /> Einen Moment …
      </p>
    );

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <p className="text-sm text-muted-foreground">
        Schritt {step === "code" ? 1 : 2} von 2
      </p>
      {step === "code" ? (
        <section className="space-y-4">
          <h1 className="text-2xl font-semibold tracking-tight">
            Dein Recovery-Code
          </h1>
          <p className="text-sm text-pretty text-muted-foreground">
            Verlierst du deinen Passkey, kommst du nur mit diesem Code wieder an
            dein Konto und deine Daten. Leg ihn in deinen Passwort-Manager oder
            schreib ihn auf. Er wird nicht noch einmal angezeigt.
          </p>
          <RecoveryCode code={code!} noted={noted} onNoted={setNoted} />
          <Button disabled={!noted} onClick={() => setStep("data")}>
            Weiter
          </Button>
        </section>
      ) : (
        <section className="space-y-4">
          <h1 className="text-2xl font-semibold tracking-tight">
            Deine Daten für den Antrag
          </h1>
          <p className="text-sm text-pretty text-muted-foreground">
            Das steht im Fahrgastrechte-Formular an die Bahn. Es wird in deinem
            Browser verschlüsselt; der Server sieht es nie. Du kannst das auch
            später auf der Konto-Seite machen.
          </p>
          <ProfileForm
            key={legacy ? "legacy" : "empty"}
            initial={legacy ? { ...EMPTY_PROFILE, ...legacy } : EMPTY_PROFILE}
            submitLabel="Speichern"
            onSubmit={finish}
            onCancel={() => finish(null)}
            cancelLabel="Später"
            extra={
              <label className="flex items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={remember}
                  onChange={(e) => setRemember(e.target.checked)}
                  className="mt-0.5 size-4"
                />
                <RememberText />
              </label>
            }
          />
        </section>
      )}
    </div>
  );
}
