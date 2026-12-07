import Link from "next/link";

export default function NotFound() {
  return (
    <div className="space-y-3 py-10">
      <p className="caps text-muted-foreground">Fehler 404</p>
      <h1 className="font-display text-4xl font-bold">Dieser Zug fällt heute aus.</h1>
      <p className="text-muted-foreground">Die Seite gibt es nicht. Bitte nimm eine andere Verbindung:</p>
      <Link href="/" className="inline-block font-semibold underline decoration-gelb decoration-2 underline-offset-4">
        Zur Tafel
      </Link>
    </div>
  );
}
