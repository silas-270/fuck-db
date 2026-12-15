import Link from "next/link";

export default function NotFound() {
  return (
    <div className="space-y-3 py-10">
      <h1 className="text-3xl font-semibold tracking-tight">Seite nicht gefunden</h1>
      <Link href="/" className="inline-block font-semibold text-primary hover:underline">
        Zur Tafel
      </Link>
    </div>
  );
}
