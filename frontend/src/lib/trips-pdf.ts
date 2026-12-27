// Fahrtenübersicht für den Antrag: eine Tabelle, die man in einer halben Minute prüfen kann. Der Inhalt kommt
// vom Server (backend/src/tracker/euform.py, appendix), gezeichnet wird hier, weil Name und Vertragsnummer nur
// der Browser kennt. Schwarz auf Weiß und nichts unter 9 pt: Das wird ausgedruckt oder nebenher gelesen.

import {
  PDFDocument,
  rgb,
  StandardFonts,
  type PDFFont,
  type PDFPage,
} from "pdf-lib";

export type TripsContent = {
  title: string;
  facts: [string, string][];
  rows: {
    date: string;
    route: string;
    planned: string;
    actual: string;
    delay: string;
    details: string[];
  }[];
  total: string;
  sums: [string, string][];
  source: string | null;
  quote: string;
  quote_source: string;
};

const [W, H, LEFT, RIGHT, TOP, BOTTOM] = [595, 842, 56, 539, 56, 60];
const BLACK = rgb(0, 0, 0);
const GRAY = rgb(0.35, 0.35, 0.35);
const LINE = rgb(0.75, 0.75, 0.75);
// Spalten: Datum und Strecke linksbündig, die Zeiten rechtsbündig an ihrer Kante
const ROUTE = 116;
const COLS = [404, 474, RIGHT];

/** Zeichen, die die Standardschrift nicht hat: ohne Akzent (š -> s), sonst ? */
function safe(text: string, known: Set<number>): string {
  const ok = (c: string) => known.has(c.codePointAt(0)!);
  return [...text]
    .map((c) => {
      if (ok(c)) return c;
      const plain = c.normalize("NFD")[0];
      return ok(plain) ? plain : (({ ł: "l", Ł: "L" })[c] ?? "?");
    })
    .join("");
}

function wrap(text: string, font: PDFFont, size: number, max: number) {
  const out: string[] = [];
  let line = "";
  for (const word of text.split(" ")) {
    const next = line ? `${line} ${word}` : word;
    if (line && font.widthOfTextAtSize(next, size) > max) {
      out.push(line);
      line = word;
    } else line = next;
  }
  return [...out, line];
}

export async function tripsPdf(
  c: TripsContent,
): Promise<Uint8Array<ArrayBuffer>> {
  const doc = await PDFDocument.create();
  doc.setTitle(c.title);
  doc.setLanguage("de-DE");
  const font = await doc.embedFont(StandardFonts.Helvetica);
  const bold = await doc.embedFont(StandardFonts.HelveticaBold);
  const known = new Set(font.getCharacterSet());

  let page: PDFPage = doc.addPage([W, H]);
  let y = H - TOP;

  type Style = { size?: number; f?: PDFFont; color?: typeof BLACK };
  const text = (
    s: string,
    x: number,
    { size = 10, f = font, color = BLACK }: Style = {},
  ) => page.drawText(safe(s, known), { x, y, size, font: f, color });
  const right = (s: string, x: number, o: Style = {}) =>
    text(s, x - (o.f ?? font).widthOfTextAtSize(safe(s, known), o.size ?? 10), o);
  const rule = (at: number, color = LINE) =>
    page.drawLine({
      start: { x: LEFT, y: at },
      end: { x: RIGHT, y: at },
      thickness: 0.6,
      color,
    });
  const lines = (s: string, max: number, size = 10) =>
    wrap(safe(s, known), font, size, max);
  const header = () => {
    const o = { f: bold, size: 9.5 };
    text("Datum", LEFT, o);
    text("Strecke", ROUTE, o);
    right("Ankunft geplant", COLS[0], o);
    right("tatsächlich", COLS[1], o);
    right("Verspätung", COLS[2], o);
    rule(y - 6, BLACK);
    y -= 21;
  };
  /** Neue Seite, wenn `height` nicht mehr passt */
  const room = (height: number, table = false) => {
    if (y - height >= BOTTOM) return;
    page = doc.addPage([W, H]);
    y = H - TOP;
    if (table) header();
  };

  y -= 8;
  text(c.title, LEFT, { f: bold, size: 16 });
  y -= 26;
  for (const [label, value] of c.facts) {
    text(label, LEFT, { color: GRAY });
    for (const l of lines(value, RIGHT - ROUTE)) {
      text(l, ROUTE);
      y -= 14;
    }
  }
  y -= 16;
  header();

  for (const r of c.rows) {
    const route = lines(r.route, COLS[0] - 40 - ROUTE);
    const details = r.details.flatMap((d) => lines(d, RIGHT - ROUTE, 9));
    room(route.length * 13 + details.length * 12, true);
    text(r.date, LEFT);
    right(r.planned, COLS[0]);
    right(r.actual, COLS[1]);
    right(r.delay, COLS[2], { f: bold });
    for (const l of route) {
      text(l, ROUTE);
      y -= 13;
    }
    for (const l of details) {
      text(l, ROUTE, { size: 9, color: GRAY });
      y -= 12;
    }
    rule(y + 5);
    y -= 10;
  }

  // Summe und Rechnung bleiben zusammen
  room(24 + c.sums.length * 16);
  text("Zusammen", ROUTE, { f: bold });
  right(c.total, COLS[2], { f: bold });
  y -= 30;
  c.sums.forEach(([label, value], i) => {
    const f = i === c.sums.length - 1 ? bold : font;
    text(label, LEFT, { f });
    right(value, RIGHT, { f });
    y -= 16;
  });

  const note = (s: string, gap: number) => {
    const ls = lines(s, RIGHT - LEFT, 9);
    room(ls.length * 12);
    for (const l of ls) {
      text(l, LEFT, { size: 9, color: GRAY });
      y -= 12;
    }
    y -= gap;
  };
  y -= 14;
  room(90); // Zitat und Fundstelle nicht trennen
  if (c.source) note(c.source, 8);
  note(c.quote, 2);
  note(c.quote_source, 0);

  const pages = doc.getPages();
  if (pages.length > 1)
    pages.forEach((p, i) => {
      const s = `Seite ${i + 1} von ${pages.length}`;
      p.drawText(s, {
        x: RIGHT - font.widthOfTextAtSize(s, 9),
        y: 34,
        size: 9,
        font,
        color: GRAY,
      });
    });
  return (await doc.save()) as Uint8Array<ArrayBuffer>;
}
