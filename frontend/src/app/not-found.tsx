import Link from "next/link";

export default function NotFound() {
  return (
    <div className="space-y-3 py-10">
      <p className="text-sm font-medium text-muted-foreground">Fehler 404</p>
      <h1 className="text-3xl font-semibold tracking-tight">Dieser Zug fällt heute aus.</h1>
      <p className="text-muted-foreground">Die Seite gibt es nicht. Bitte nimm eine andere Verbindung:</p>
      <Link href="/" className="inline-block font-semibold text-primary hover:underline">
        Zur Tafel
      </Link>
    </div>
  );
}
