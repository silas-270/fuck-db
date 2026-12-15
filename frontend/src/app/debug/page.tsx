"use client";

import * as React from "react";
import Link from "next/link";
import { toast } from "sonner";
import {
  AlertTriangle,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleUserRound,
  Copy,
  KeyRound,
  Loader2,
  Monitor,
  Pencil,
  Plus,
  Smartphone,
  Trash2,
  UserPlus,
  X,
} from "lucide-react";

import type {
  Chain,
  Claim,
  DelayCase,
  Invite,
  Station,
  Status,
  Watch,
} from "@/lib/types";
import type { ProfileData } from "@/lib/vault";
import { cn } from "@/lib/utils";
import { dateTime, hm, serviceDate } from "@/lib/format";
import {
  PageHeader,
  StatusLight,
  TopBar,
  WIDTH,
} from "@/components/app-shell";
import {
  Board,
  BoardRow,
  BoardSkeleton,
  Count,
  ErrorNotice,
  Notice,
} from "@/components/board";
import { DelayTile, LineBadge, Route, Stamp } from "@/components/bits";
import {
  ClaimMeterCard,
  MeterSkeleton,
  PendingClaimBanner,
} from "@/components/claim-meter";
import { Logo } from "@/components/logo";
import { ChainRow } from "@/components/route-chains";
import {
  ProfileForm,
  RecoveryCode,
  UnlockControls,
} from "@/components/profile-board";
import { StationPicker } from "@/components/station-picker";
import { AuthError, AuthFrame } from "@/components/auth";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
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
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";

type ViewportMode = "desktop" | "mobile";

// ---------- Beispieldaten für alle Zustände ----------

const NOW = "2026-12-14T14:32:00+01:00";

const STATUS_OK: Status = {
  now: NOW,
  demo: false,
  watches: 3,
  open_runs: 2,
  review: 4,
  confirmed: 8,
  pending_claims: [{ month: "2026-11", phase: "beleg_fehlt" }],
  heartbeat: {
    tick: {
      job: "tick",
      last_ok_at: "2026-12-14T14:31:00+01:00",
      last_error: null,
      last_error_at: null,
    },
    source: {
      job: "source",
      last_ok_at: "2026-12-14T14:31:00+01:00",
      last_error: null,
      last_error_at: null,
    },
  },
};

const STATUS_TRACKER_ERR: Status = {
  ...STATUS_OK,
  demo: true,
  heartbeat: {
    tick: {
      job: "tick",
      last_ok_at: "2026-12-14T13:45:00+01:00",
      last_error: null,
      last_error_at: null,
    },
    source: STATUS_OK.heartbeat.source,
  },
};

const BASE_CLAIM: Claim = {
  month: "2026-12",
  phase: "sammeln",
  cases: 3,
  skipped: [],
  total_min: 145,
  units: 2,
  unit_min: 60,
  rate_cents: 150,
  raw_cents: 300,
  payable_cents: 300,
  cap_cents: 1575,
  bagatelle_cents: 400,
  due: false,
  cap_reached: false,
  min_for_due: 180,
  min_for_cap: 660,
  price: { cents: 6300, source: "vormonat", from_month: "2026-11" },
  receipt: null,
  sendable_from: "2027-01-01",
  expires: "2028-01-01",
  prepared: null,
  sent_at: null,
};

const RECEIPT_SAMPLE = {
  month: "2026-11",
  price_cents: 6300,
  filename: "Rechnung-Deutschlandticket.pdf",
  content_type: "application/pdf",
  size: 48213,
  uploaded_at: NOW,
};

const CLAIMS: { label: string; claim: Claim }[] = [
  {
    label: "sammeln · unter 4 € (Prognose, Rechnung fehlt)",
    claim: BASE_CLAIM,
  },
  {
    label: "sammeln · über 4 € (mit Rechnung)",
    claim: {
      ...BASE_CLAIM,
      cases: 5,
      total_min: 265,
      units: 4,
      raw_cents: 600,
      payable_cents: 600,
      due: true,
      price: { cents: 6300, source: "beleg", from_month: "2026-12" },
      receipt: { ...RECEIPT_SAMPLE, month: "2026-12" },
    },
  },
  {
    label: "obergrenze · 25 % erreicht",
    claim: {
      ...BASE_CLAIM,
      phase: "obergrenze",
      cases: 11,
      total_min: 710,
      units: 11,
      raw_cents: 1650,
      payable_cents: 1575,
      due: true,
      cap_reached: true,
      price: { cents: 6300, source: "beleg", from_month: "2026-12" },
      receipt: { ...RECEIPT_SAMPLE, month: "2026-12" },
      prepared: { reason: "cap", at: NOW },
    },
  },
  {
    label: "beleg_fehlt · Vormonat wartet auf Rechnung",
    claim: {
      ...BASE_CLAIM,
      month: "2026-11",
      phase: "beleg_fehlt",
      cases: 6,
      total_min: 390,
      units: 6,
      raw_cents: 900,
      payable_cents: 900,
      due: true,
      sendable_from: "2026-12-01",
      expires: "2027-12-01",
      prepared: { reason: "month_end", at: NOW },
    },
  },
  {
    label: "bereit · Antrag fertig zum Senden",
    claim: {
      ...BASE_CLAIM,
      month: "2026-11",
      phase: "bereit",
      cases: 6,
      total_min: 390,
      units: 6,
      raw_cents: 900,
      payable_cents: 900,
      due: true,
      price: { cents: 6300, source: "beleg", from_month: "2026-11" },
      receipt: RECEIPT_SAMPLE,
      sendable_from: "2026-12-01",
      expires: "2027-12-01",
      prepared: { reason: "month_end", at: NOW },
    },
  },
  {
    label: "gesendet · Beantragt",
    claim: {
      ...BASE_CLAIM,
      month: "2026-10",
      phase: "gesendet",
      cases: 7,
      total_min: 440,
      units: 7,
      raw_cents: 1050,
      payable_cents: 1050,
      due: true,
      price: { cents: 6300, source: "beleg", from_month: "2026-10" },
      receipt: { ...RECEIPT_SAMPLE, month: "2026-10" },
      sendable_from: "2026-11-01",
      expires: "2027-11-01",
      prepared: { reason: "month_end", at: NOW },
      sent_at: "2026-11-02T09:15:00+01:00",
    },
  },
  {
    label: "verfallen · unter 4 € am Monatsende",
    claim: {
      ...BASE_CLAIM,
      month: "2026-09",
      phase: "verfallen",
      cases: 1,
      total_min: 47,
      units: 0,
      raw_cents: 0,
      payable_cents: 0,
      due: false,
      price: { cents: 6300, source: "beleg", from_month: "2026-09" },
      receipt: { ...RECEIPT_SAMPLE, month: "2026-09" },
      sendable_from: "2026-10-01",
      expires: "2027-10-01",
    },
  },
  {
    label: "verjaehrt · Frist abgelaufen",
    claim: {
      ...BASE_CLAIM,
      month: "2025-10",
      phase: "verjaehrt",
      cases: 4,
      total_min: 210,
      units: 3,
      raw_cents: 450,
      payable_cents: 450,
      due: true,
      sendable_from: "2025-11-01",
      expires: "2026-11-01",
    },
  },
];

const CASES: DelayCase[] = [
  {
    id: 1,
    service_date: "2026-12-14",
    line: "MEX18",
    train_number: "19101",
    origin: "Stuttgart Hbf",
    destination: "Osterburken",
    from_eva: "8000096",
    from_name: "Stuttgart Hbf",
    to_eva: "8000295",
    to_name: "Osterburken",
    planned_dep: "2026-12-14T07:12:00+01:00",
    actual_dep: "2026-12-14T07:24:00+01:00",
    planned_arr: "2026-12-14T08:07:00+01:00",
    actual_arr: "2026-12-14T08:31:00+01:00",
    arr_delay_min: 24,
    cause_codes: [],
    exclusion_hints: [],
    coupled: [],
    stops: [],
  },
  {
    id: 2,
    service_date: "2026-12-13",
    line: "RE8",
    train_number: "19102",
    origin: "Osterburken",
    destination: "Stuttgart Hbf",
    from_eva: "8000295",
    from_name: "Osterburken",
    to_eva: "8000096",
    to_name: "Stuttgart Hbf",
    planned_dep: "2026-12-13T17:48:00+01:00",
    actual_dep: "2026-12-13T18:10:00+01:00",
    planned_arr: "2026-12-13T18:43:00+01:00",
    actual_arr: "2026-12-13T19:30:00+01:00",
    arr_delay_min: 47,
    cause_codes: [],
    exclusion_hints: [],
    coupled: [],
    stops: [],
  },
  {
    id: 3,
    service_date: "2026-12-13",
    line: "MEX12",
    train_number: "19103",
    origin: "Stuttgart Hbf",
    destination: "Tübingen Hbf",
    from_eva: "8000096",
    from_name: "Stuttgart Hbf",
    to_eva: "8000141",
    to_name: "Tübingen Hbf",
    planned_dep: "2026-12-13T06:42:00+01:00",
    actual_dep: "2026-12-13T07:20:00+01:00",
    planned_arr: "2026-12-13T07:37:00+01:00",
    actual_arr: "2026-12-13T09:00:00+01:00",
    arr_delay_min: 83,
    cause_codes: ["Personen im Gleis"],
    exclusion_hints: ["Personen im Gleis"],
    coupled: [],
    stops: [],
  },
];

const CHAINS: Chain[] = [
  {
    id: "c1",
    route: ["Tübingen Hbf", "Stuttgart Hbf", "Heilbronn Hbf"],
    from_name: "Tübingen Hbf",
    to_name: "Heilbronn Hbf",
    complete: true,
    status: "done",
    planned_dep: "2026-12-14T06:42:00+01:00",
    planned_arr: "2026-12-14T08:30:00+01:00",
    actual_arr: "2026-12-14T09:22:00+01:00",
    delay_min: 52,
    case_ids: [1, 2],
    legs: [
      {
        run_id: 11,
        case_id: 1,
        line: "MEX12",
        train_number: "19201",
        from_name: "Tübingen Hbf",
        to_name: "Stuttgart Hbf",
        planned_dep: "2026-12-14T06:42:00+01:00",
        actual_dep: "2026-12-14T06:45:00+01:00",
        planned_arr: "2026-12-14T07:35:00+01:00",
        actual_arr: "2026-12-14T08:01:00+01:00",
        arr_delay_min: 26,
        arrived: true,
        cancelled: false,
        through: false,
        planned_instead: null,
      },
      {
        run_id: 12,
        case_id: 2,
        line: "MEX18",
        train_number: "19202",
        from_name: "Stuttgart Hbf",
        to_name: "Heilbronn Hbf",
        planned_dep: "2026-12-14T07:45:00+01:00",
        actual_dep: "2026-12-14T08:15:00+01:00",
        planned_arr: "2026-12-14T08:30:00+01:00",
        actual_arr: "2026-12-14T09:22:00+01:00",
        arr_delay_min: 52,
        arrived: true,
        cancelled: false,
        through: true,
        planned_instead: "RE8 07:42",
      },
    ],
  },
  {
    id: "c2",
    route: ["Stuttgart Hbf", "Heilbronn Hbf", "Osterburken"],
    from_name: "Stuttgart Hbf",
    to_name: "Osterburken",
    complete: false,
    status: "uncertain",
    planned_dep: "2026-12-14T16:12:00+01:00",
    planned_arr: "2026-12-14T17:38:00+01:00",
    actual_arr: null,
    delay_min: null,
    case_ids: [3],
    legs: [
      {
        run_id: 13,
        case_id: null,
        line: "RE8",
        train_number: "19203",
        from_name: "Stuttgart Hbf",
        to_name: "Heilbronn Hbf",
        planned_dep: "2026-12-14T16:12:00+01:00",
        actual_dep: null,
        planned_arr: "2026-12-14T16:55:00+01:00",
        actual_arr: null,
        arr_delay_min: null,
        arrived: false,
        cancelled: true,
        through: false,
        planned_instead: null,
      },
    ],
  },
];

const WATCHES: Watch[] = [
  {
    id: 1,
    lines: ["MEX18", "RE8"],
    from_name: "Stuttgart Hbf",
    to_name: "Osterburken",
    from_eva: "8000096",
    to_eva: "8000295",
    both: true,
    stops: 6,
    open_runs: 2,
    created_at: "2026-11-01",
  },
  {
    id: 2,
    lines: ["S41", "RE8"],
    from_name: "Heilbronn Hbf",
    to_name: "Neckarsulm",
    from_eva: "8000157",
    to_eva: "8004128",
    both: false,
    stops: 2,
    open_runs: 0,
    created_at: "2026-11-15",
  },
];

const PROFILE_DATA: ProfileData = {
  first_name: "Max",
  last_name: "Mustermann",
  street: "Bahnhofstraße 12",
  zip: "70173",
  city: "Stuttgart",
  email: "max@example.de",
  contract_number: "DT-123456789",
  iban: "DE89370400440532013000",
  account_holder: "",
};

const INVITES: Invite[] = [
  {
    id: 1,
    note: "Anna",
    created_at: "2026-12-10T10:00:00+01:00",
    expires_at: "2026-12-17T10:00:00+01:00",
  },
];

// ---------- Hilfskomponenten für die Übersicht ----------

function Section({
  title,
  id,
  children,
}: {
  title: string;
  id: string;
  children: React.ReactNode;
}) {
  return (
    <section id={id} className="space-y-4 border-t pt-8 first:border-t-0 first:pt-0">
      <h2 className="text-lg font-semibold tracking-tight">{title}</h2>
      <div className="space-y-6">{children}</div>
    </section>
  );
}

function Variant({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="space-y-2">
      <p className="font-mono text-xs text-muted-foreground">{label}</p>
      {children}
    </div>
  );
}

// ---------- Hauptseite ----------

export default function DebugPage() {
  const [viewport, setViewport] = React.useState<ViewportMode>("desktop");
  const isEmbed = React.useSyncExternalStore(
    () => () => {},
    () => new URLSearchParams(window.location.search).get("embed") === "1",
    () => false,
  );
  const embedUrl = React.useSyncExternalStore(
    () => () => {},
    () => {
      const u = new URL(window.location.href);
      u.searchParams.set("embed", "1");
      return u.toString();
    },
    () => "",
  );

  if (isEmbed) {
    return (
      <div className="min-h-dvh bg-background py-6">
        <DebugShowcase />
      </div>
    );
  }

  return (
    <div className="flex min-h-dvh flex-col bg-background">
      <header className="sticky top-0 z-50 border-b bg-card/95 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between gap-3 px-4 sm:px-6 lg:px-8">
          <div className="flex min-w-0 items-center gap-3">
            <span className="truncate font-semibold">Debug · Komponenten</span>
            <Link
              href="/"
              className="hidden text-xs text-muted-foreground hover:text-foreground hover:underline sm:inline"
            >
              Zur Tafel
            </Link>
          </div>
          <ToggleGroup
            type="single"
            value={viewport}
            onValueChange={(v) => v && setViewport(v as ViewportMode)}
            className="w-auto shrink-0"
            aria-label="Ansicht umschalten"
          >
            <ToggleGroupItem value="desktop" className="h-8 px-3 text-xs">
              <Monitor className="size-3.5" /> Desktop
            </ToggleGroupItem>
            <ToggleGroupItem value="mobile" className="h-8 px-3 text-xs">
              <Smartphone className="size-3.5" /> Mobile (390 px)
            </ToggleGroupItem>
          </ToggleGroup>
        </div>
      </header>

      {viewport === "mobile" ? (
        <div className="flex flex-1 justify-center bg-muted/50 p-4 sm:p-6">
          <iframe
            title="Mobile-Vorschau (390 px)"
            src={embedUrl}
            className="h-[calc(100dvh-6.5rem)] w-[390px] max-w-full rounded-2xl border-4 border-foreground/15 bg-background shadow-2xl"
          />
        </div>
      ) : (
        <div className="py-6 sm:py-8">
          <DebugShowcase />
        </div>
      )}
    </div>
  );
}

function DebugShowcase() {
  const [toggleVal, setToggleVal] = React.useState("cases");
  const [direction, setDirection] = React.useState("both");
  const [pickedStation, setPickedStation] = React.useState<Station | null>({
    eva: "8000096",
    name: "Stuttgart Hbf",
  });
  const [emptyStation, setEmptyStation] = React.useState<Station | null>(null);
  const [codeNoted, setCodeNoted] = React.useState(false);

  return (
    <div className={cn(WIDTH, "space-y-10")}>
      {/* 1. Marke & Kopfleiste */}
      <Section id="topbar" title="1. Marke, Kopfleiste & Seitenkopf">
        <Variant label="Logo (md / lg)">
          <div className="flex flex-wrap items-center gap-6 rounded-xl border bg-card p-4">
            <Logo size="md" />
            <Logo size="lg" />
          </div>
        </Variant>

        <Variant label="TopBar · Normal (Tafel aktiv, Läuft, Zähler)">
          <div className="overflow-hidden rounded-xl border">
            <TopBar>
              <nav className="flex items-center gap-0.5 sm:gap-1">
                <span className="flex h-9 items-center gap-1.5 rounded-lg bg-accent px-2 text-sm font-medium text-foreground sm:gap-2 sm:px-3">
                  <span className="trim-caps">Tafel</span>
                  <Count n={4} />
                </span>
                <span className="flex h-9 items-center rounded-lg px-2 text-sm font-medium text-muted-foreground sm:px-3">
                  <span className="trim-caps">Strecken</span>
                </span>
              </nav>
              <div className="ml-auto flex items-center gap-1.5 sm:gap-2">
                <StatusLight status={STATUS_OK} />
                <span className="-mr-2 flex size-9 items-center justify-center rounded-lg text-muted-foreground">
                  <CircleUserRound className="size-4" />
                </span>
              </div>
            </TopBar>
          </div>
        </Variant>

        <Variant label="TopBar · Demo-Schild + Störung + Konto aktiv">
          <div className="overflow-hidden rounded-xl border">
            <TopBar>
              <nav className="flex items-center gap-0.5 sm:gap-1">
                <span className="flex h-9 items-center rounded-lg px-2 text-sm font-medium text-muted-foreground sm:px-3">
                  <span className="trim-caps">Tafel</span>
                </span>
                <span className="flex h-9 items-center rounded-lg px-2 text-sm font-medium text-muted-foreground sm:px-3">
                  <span className="trim-caps">Strecken</span>
                </span>
              </nav>
              <div className="ml-auto flex items-center gap-1.5 sm:gap-2">
                <span className="rounded-md bg-gelb px-1.5 py-0.5 text-xs font-semibold text-gelb-foreground sm:px-2">
                  Demo
                </span>
                <StatusLight status={STATUS_TRACKER_ERR} />
                <span className="-mr-2 flex size-9 items-center justify-center rounded-lg bg-accent text-foreground">
                  <CircleUserRound className="size-4" />
                </span>
              </div>
            </TopBar>
          </div>
        </Variant>

        <Variant label="PageHeader">
          <div className="rounded-xl border bg-card p-4">
            <PageHeader title="Strecken">
              <Button>
                <Plus /> Strecke
              </Button>
            </PageHeader>
          </div>
        </Variant>
      </Section>

      {/* 2. Hinweise & Banner */}
      <Section id="banners" title="2. Hinweise & Banner">
        <Variant label="Betriebsstörung (Tracker oder Schnittstelle)">
          <div
            role="alert"
            className="flex gap-3 rounded-xl border border-sev-2/30 bg-sev-2/8 px-5 py-4 text-sm"
          >
            <AlertTriangle className="mt-0.5 size-4 shrink-0 text-sev-2" />
            <div>
              <p className="font-semibold">
                Betriebsstörung: Der Tracker fragt gerade keine Züge ab.
              </p>
              <p className="text-muted-foreground">
                Neue Verspätungen werden erst wieder erkannt, wenn das behoben
                ist (zuletzt ok: {dateTime("2026-12-14T13:45:00+01:00")}).
              </p>
            </div>
          </div>
        </Variant>

        <Variant label="PendingClaim · beleg_fehlt (+ weitere)">
          <PendingClaimBanner
            month="2026-11"
            phase="beleg_fehlt"
            more={1}
            onClick={() => toast("Springt zu November 2026")}
          />
        </Variant>

        <Variant label="PendingClaim · bereit">
          <PendingClaimBanner
            month="2026-10"
            phase="bereit"
            onClick={() => toast("Springt zu Oktober 2026")}
          />
        </Variant>
      </Section>

      {/* 3. Entschädigungs-Leiste */}
      <Section id="claim-meter" title="3. Entschädigungs-Leiste (alle Phasen)">
        {CLAIMS.map(({ label, claim }) => (
          <Variant key={label} label={label}>
            <ClaimMeterCard claim={claim} />
          </Variant>
        ))}
        <Variant label="MeterSkeleton (Ladezustand)">
          <MeterSkeleton />
        </Variant>
      </Section>

      {/* 4. Tafel (Board) & allgemeine Zustände */}
      <Section id="board" title="4. Tafel & Zustände (Laden, Leer, Fehler)">
        <Variant label="Board mit ToggleGroup (aside)">
          <Board
            title={
              <>
                Zu prüfen <Count n={3} />
              </>
            }
            aside={
              <ToggleGroup
                type="single"
                value={toggleVal}
                onValueChange={(v) => v && setToggleVal(v)}
                className="w-auto shrink-0"
              >
                <ToggleGroupItem value="cases" className="h-7 px-2.5 text-xs">
                  Einzeln
                </ToggleGroupItem>
                <ToggleGroupItem value="routes" className="h-7 px-2.5 text-xs">
                  Routen
                </ToggleGroupItem>
              </ToggleGroup>
            }
          >
            <BoardRow>
              <span className="text-sm text-muted-foreground">
                Beispielzeile in einer Tafel
              </span>
            </BoardRow>
          </Board>
        </Variant>

        <Variant label="Board · busy={true} (Blättern)">
          <Board
            busy
            title="Dezember 2026"
            aside={
              <div className="-mr-2 flex items-center">
                <button
                  type="button"
                  className="flex size-8 items-center justify-center rounded-lg text-muted-foreground"
                  aria-label="Vormonat"
                >
                  <ChevronLeft className="size-4" />
                </button>
                <button
                  type="button"
                  disabled
                  className="flex size-8 items-center justify-center rounded-lg text-muted-foreground opacity-30"
                  aria-label="Folgemonat"
                >
                  <ChevronRight className="size-4" />
                </button>
              </div>
            }
          >
            <BoardRow>
              <span className="text-sm">Gedimmte Liste während des Ladens</span>
            </BoardRow>
          </Board>
        </Variant>

        <Variant label="BoardSkeleton (tile={true} & tile={false})">
          <div className="grid gap-4 lg:grid-cols-2">
            <Board title="Lädt mit Zeit/Feld">
              <BoardSkeleton rows={2} tile />
            </Board>
            <Board title="Lädt ohne Zeit/Feld">
              <BoardSkeleton rows={2} tile={false} />
            </Board>
          </div>
        </Variant>

        <Variant label="Notice (Leerzustand) & ErrorNotice">
          <div className="grid gap-4 lg:grid-cols-2">
            <Board title="Leer">
              <Notice title="Noch keine Fahrten in diesem Monat.">
                Bestätigte Verspätungen landen hier.
              </Notice>
            </Board>
            <Board title="Fehler">
              <ErrorNotice
                error={new Error("Backend nicht erreichbar (503)")}
                onRetry={() => toast("Erneut versucht")}
              />
            </Board>
          </div>
        </Variant>
      </Section>

      {/* 5. Verspätungen, Prüfliste, Monat & Ketten */}
      <Section
        id="rows"
        title="5. Verspätungs-Elemente, Prüfliste, Monat & Ketten"
      >
        <Variant label="DelayTile (3 Schweregrade + gedimmt), LineBadge, Route, Stamp">
          <div className="flex flex-wrap items-center gap-3 rounded-xl border bg-card p-4">
            <DelayTile minutes={24} />
            <DelayTile minutes={47} />
            <DelayTile minutes={83} />
            <DelayTile minutes={12} className="opacity-40" />
            <span className="mx-1 h-5 w-px bg-border" />
            {["MEX18", "RE8", "MEX12", "RB12", "S1", "S41", "ICE"].map((l) => (
              <LineBadge key={l} name={l} />
            ))}
            <span className="mx-1 h-5 w-px bg-border" />
            <Route from="Stuttgart Hbf" to="Osterburken" />
            <Route from="Stuttgart Hbf" to="Tübingen Hbf" both />
            <Stamp>beantragt</Stamp>
          </div>
        </Variant>

        <Variant label="Prüfliste · CaseRow (normal, Ausschlussgrund, leaving)">
          <Board title={<>Zu prüfen <Count n={3} /></>}>
            {CASES.map((c, idx) => (
              <BoardRow key={c.id} leaving={idx === 2 && false}>
                <div className="w-14 shrink-0 sm:w-20">
                  <p className="text-lg leading-tight font-semibold tabular-nums">
                    {hm(c.planned_dep)}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {serviceDate(c.service_date)}
                  </p>
                </div>
                <div className="min-w-0 flex-1 space-y-1">
                  <p className="text-pretty break-words">
                    <Route from={c.from_name} to={c.to_name} />
                  </p>
                  <LineBadge name={c.line} />
                  {c.exclusion_hints.length > 0 && (
                    <p className="flex items-start gap-1.5 text-xs text-sev-2">
                      <AlertTriangle className="mt-px size-3.5 shrink-0" />
                      <span>
                        Gemeldet: {c.exclusion_hints.join(", ")}. Dafür zahlt
                        die Bahn meist nicht.
                      </span>
                    </p>
                  )}
                </div>
                <DelayTile
                  minutes={c.arr_delay_min ?? 0}
                  className="hidden sm:inline-flex"
                />
                <div className="flex shrink-0 flex-col items-end gap-1.5 sm:flex-row sm:items-center sm:gap-2">
                  <DelayTile
                    minutes={c.arr_delay_min ?? 0}
                    className="sm:hidden"
                  />
                  <div className="flex gap-1.5 sm:gap-2">
                    <Button
                      variant="outline"
                      size="icon"
                      className="size-9 hover:border-destructive/40 hover:bg-destructive/8 hover:text-destructive sm:size-10"
                      aria-label="Verwerfen"
                    >
                      <X />
                    </Button>
                    <Button
                      size="icon"
                      className="size-9 sm:size-10"
                      aria-label="Mitgefahren"
                    >
                      <Check strokeWidth={2.5} />
                    </Button>
                  </div>
                </div>
              </BoardRow>
            ))}
          </Board>
        </Variant>

        <Variant label="Monatstafel · Zeilen (normal, beantragt, zählt nicht)">
          <Board title="Dezember 2026 · 3 Fahrten">
            <BoardRow>
              <div className="w-14 shrink-0 text-sm font-medium text-muted-foreground tabular-nums sm:w-20">
                Mo., 02.12.
              </div>
              <div className="min-w-0 flex-1 space-y-1">
                <p className="text-pretty break-words">
                  <Route from="Stuttgart Hbf" to="Osterburken" />
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  <LineBadge name="MEX18" />
                </div>
              </div>
              <DelayTile minutes={31} />
            </BoardRow>
            <BoardRow>
              <div className="w-14 shrink-0 text-sm font-medium text-muted-foreground tabular-nums sm:w-20">
                Di., 03.12.
              </div>
              <div className="min-w-0 flex-1 space-y-1">
                <p className="text-pretty break-words">
                  <Route from="Osterburken" to="Stuttgart Hbf" />
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  <LineBadge name="RE8" />
                  <Stamp>beantragt</Stamp>
                </div>
              </div>
              <DelayTile minutes={62} />
            </BoardRow>
            <BoardRow>
              <div className="w-14 shrink-0 text-sm font-medium text-muted-foreground tabular-nums sm:w-20">
                Fr., 21.11.
              </div>
              <div className="min-w-0 flex-1 space-y-1">
                <p className="text-pretty break-words">
                  <Route from="Stuttgart Hbf" to="Osterburken" />
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  <LineBadge name="MEX18" />
                  <span className="text-xs text-muted-foreground">
                    zählt nicht: Ankunft in Osterburken unter 20 min zu spät
                  </span>
                </div>
              </div>
              <DelayTile minutes={12} className="opacity-40" />
            </BoardRow>
          </Board>
        </Variant>

        <Variant label="Smarter Modus · ChainRow (done & uncertain/cancelled)">
          <Board title="Routen">
            {CHAINS.map((c) => (
              <ChainRow key={c.id} c={c} />
            ))}
          </Board>
        </Variant>
      </Section>

      {/* 6. Strecken & Bahnhofssuche */}
      <Section id="watches" title="6. Strecken & Bahnhofssuche">
        <Variant label="Überwachte Strecken (beide Richtungen & einfach)">
          <Board title={<>Überwacht <Count n={2} /></>}>
            {WATCHES.map((w) => (
              <BoardRow key={w.id}>
                <div className="flex min-w-0 flex-1 flex-col gap-1.5 sm:flex-row sm:items-center sm:justify-between sm:gap-6">
                  <p className="text-pretty">
                    <Route from={w.from_name} to={w.to_name} both={w.both} />
                  </p>
                  <div className="flex flex-wrap gap-1 sm:justify-end">
                    {w.lines.map((l) => (
                      <LineBadge key={l} name={l} />
                    ))}
                  </div>
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  title="Entfernen"
                  className="-mr-2 text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                >
                  <Trash2 />
                </Button>
              </BoardRow>
            ))}
          </Board>
        </Variant>

        <Variant label="StationPicker (leer & gewählt) + Richtung-Toggle">
          <div className="grid gap-4 rounded-xl border bg-card p-4 sm:grid-cols-2">
            <StationPicker
              id="dbg-from"
              label="Von (gewählt)"
              placeholder="Bahnhof suchen"
              value={pickedStation}
              onChange={setPickedStation}
            />
            <StationPicker
              id="dbg-to"
              label="Nach (leer)"
              placeholder="Bahnhof suchen"
              value={emptyStation}
              onChange={setEmptyStation}
            />
            <div className="sm:col-span-2">
              <ToggleGroup
                type="single"
                value={direction}
                onValueChange={(v) => v && setDirection(v)}
              >
                <ToggleGroupItem value="both">Hin und zurück</ToggleGroupItem>
                <ToggleGroupItem value="fwd">Nur hin</ToggleGroupItem>
                <ToggleGroupItem value="back">Nur zurück</ToggleGroupItem>
              </ToggleGroup>
            </div>
          </div>
        </Variant>
      </Section>

      {/* 7. Konto, Profil, Einladungen & Auth */}
      <Section id="account" title="7. Konto, Profil, Einladungen & Auth">
        <Variant label="Profil · Leer & Verschlüsselt">
          <div className="grid gap-4 lg:grid-cols-2">
            <Board title="Profil">
              <Notice title="Noch kein Profil. Ohne Name, Adresse und IBAN kann kein Antrag rausgehen.">
                <Button className="mt-3">Profil anlegen</Button>
              </Notice>
            </Board>
            <Board title="Profil · verschlüsselt">
              <li className="flex flex-col gap-3 px-4 py-5 sm:px-5">
                <p className="text-sm">
                  Dein Profil ist verschlüsselt. Einmal entsperren, danach
                  bleibt es auf diesem Gerät offen.
                </p>
                <UnlockControls
                  state={{
                    profile: {
                      ciphertext: "x",
                      recovery_wrap: "x",
                      keys: [{ credential_id: "x", wrap: "x" }],
                      updated_at: NOW,
                    },
                    credentials: ["x"],
                  }}
                />
              </li>
            </Board>
          </div>
        </Variant>

        <Variant label="Profil · Entsperrt (Ansicht)">
          <Board
            title={
              <>
                Profil{" "}
                <span className="text-xs font-normal text-muted-foreground">
                  verschlüsselt, nur in deinem Browser lesbar
                </span>
              </>
            }
            aside={
              <Button variant="ghost" size="sm">
                <Pencil /> Bearbeiten
              </Button>
            }
          >
            {[
              ["Name", `${PROFILE_DATA.first_name} ${PROFILE_DATA.last_name}`],
              [
                "Adresse",
                `${PROFILE_DATA.street}, ${PROFILE_DATA.zip} ${PROFILE_DATA.city}`,
              ],
              ["E-Mail", PROFILE_DATA.email],
              ["Deutschlandticket", PROFILE_DATA.contract_number],
              ["IBAN", "DE89 •••• •••• •••• ••30 00"],
            ].map(([k, v]) => (
              <BoardRow key={k} className="py-3">
                <span className="w-36 shrink-0 text-sm text-muted-foreground">
                  {k}
                </span>
                <span className="min-w-0 break-words">{v}</span>
              </BoardRow>
            ))}
          </Board>
        </Variant>

        <Variant label="Profil · Formular (ProfileForm)">
          <div className="rounded-xl border bg-card p-4 sm:p-5">
            <ProfileForm
              initial={PROFILE_DATA}
              submitLabel="Speichern"
              onCancel={() => {}}
              onSubmit={async () => {
                toast.success("Profil gespeichert (Demo)");
              }}
            />
          </div>
        </Variant>

        <Variant label="RecoveryCode & Einladungen">
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="rounded-xl border bg-card p-4 sm:p-5">
              <RecoveryCode
                code="ABCD-EFGH-JKLM-NPQR-STUV-WXYZ"
                noted={codeNoted}
                onNoted={setCodeNoted}
              />
            </div>
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-2">
                <Button>
                  <UserPlus /> Freund einladen
                </Button>
              </div>
              <div className="flex items-center gap-2 rounded-xl border border-gelb bg-gelb/15 px-4 py-3 text-sm">
                <code className="min-w-0 flex-1 truncate font-mono text-xs">
                  https://example.de/einladung/#mock-1
                </code>
                <Button variant="outline" size="sm">
                  <Copy /> Kopieren
                </Button>
              </div>
              <Board title={<>Offene Einladungen <Count n={1} /></>}>
                {INVITES.map((i) => (
                  <BoardRow key={i.id}>
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium">{i.note}</p>
                      <p className="text-xs text-muted-foreground">
                        Gültig bis {dateTime(i.expires_at)}
                      </p>
                    </div>
                    <Button
                      variant="ghost"
                      size="icon"
                      className="-mr-2 text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                    >
                      <Trash2 />
                    </Button>
                  </BoardRow>
                ))}
              </Board>
            </div>
          </div>
        </Variant>

        <Variant label="AuthFrame + AuthError + Login-Schaltflächen">
          <div className="overflow-hidden rounded-xl border bg-background">
            <AuthFrame
              title="Bitte einsteigen."
              lead="Verspätungen erkennen, prüfen, Geld zurückholen."
            >
              <div className="mt-6 grid gap-4">
                <AuthError>
                  Dieser Browser kann keine Passkeys. Bitte einen aktuellen
                  Browser nehmen.
                </AuthError>
                <Button size="lg">
                  <KeyRound /> Mit Passkey anmelden
                </Button>
              </div>
            </AuthFrame>
          </div>
        </Variant>
      </Section>

      {/* 8. UI-Basis, Dialoge & Toasts */}
      <Section id="ui" title="8. UI-Basis, Dialoge & Toasts">
        <Variant label="Buttons (Varianten & Größen)">
          <div className="space-y-3 rounded-xl border bg-card p-4">
            <div className="flex flex-wrap items-center gap-2">
              <Button>Default</Button>
              <Button variant="secondary">Secondary</Button>
              <Button variant="outline">Outline</Button>
              <Button variant="ghost">Ghost</Button>
              <Button variant="destructive">Destructive</Button>
              <Button variant="link">Link</Button>
              <Button disabled>
                <Loader2 className="animate-spin" /> Lädt
              </Button>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm">Small</Button>
              <Button size="default">Default</Button>
              <Button size="lg">Large</Button>
              <Button size="icon" aria-label="Icon">
                <Check />
              </Button>
              <Button size="icon-sm" variant="outline" aria-label="Icon small">
                <X />
              </Button>
            </div>
          </div>
        </Variant>

        <Variant label="Badges, Inputs & Skeleton">
          <div className="grid gap-4 rounded-xl border bg-card p-4 sm:grid-cols-2">
            <div className="flex flex-wrap items-center gap-2 sm:col-span-2">
              <Badge>Default</Badge>
              <Badge variant="secondary">Secondary</Badge>
              <Badge variant="outline">Outline</Badge>
              <Badge variant="gelb">Gelb</Badge>
              <Badge variant="success">Success</Badge>
              <Badge variant="destructive">Destructive</Badge>
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="dbg-in-ok">Input normal</Label>
              <Input id="dbg-in-ok" placeholder="Platzhalter" />
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="dbg-in-err">Input fehlerhaft</Label>
              <Input
                id="dbg-in-err"
                defaultValue="DE00"
                aria-invalid="true"
              />
            </div>
            <div className="space-y-2 sm:col-span-2">
              <Skeleton className="h-4 w-48" />
              <Skeleton className="h-8 w-full" />
            </div>
          </div>
        </Variant>

        <Variant label="Dialog & Toasts (interaktiv)">
          <div className="flex flex-wrap gap-2 rounded-xl border bg-card p-4">
            <Dialog>
              <DialogTrigger asChild>
                <Button variant="outline">Dialog öffnen</Button>
              </DialogTrigger>
              <DialogContent className="sm:max-w-sm">
                <DialogHeader>
                  <DialogTitle>Strecke entfernen?</DialogTitle>
                  <DialogDescription>
                    <Route from="Stuttgart Hbf" to="Osterburken" both /> wird
                    nicht mehr überwacht. Schon erkannte Verspätungen bleiben.
                  </DialogDescription>
                </DialogHeader>
                <DialogFooter>
                  <DialogClose asChild>
                    <Button variant="outline">Behalten</Button>
                  </DialogClose>
                  <DialogClose asChild>
                    <Button variant="destructive">Entfernen</Button>
                  </DialogClose>
                </DialogFooter>
              </DialogContent>
            </Dialog>
            <Button
              variant="outline"
              onClick={() => toast.success("Vorgemerkt für Dezember 2026")}
            >
              Toast Erfolg
            </Button>
            <Button
              variant="outline"
              onClick={() =>
                toast.error("Hat nicht geklappt", {
                  description: "Backend nicht erreichbar",
                })
              }
            >
              Toast Fehler
            </Button>
            <Button variant="outline" onClick={() => toast("Verworfen")}>
              Toast Neutral
            </Button>
          </div>
        </Variant>
      </Section>
    </div>
  );
}
