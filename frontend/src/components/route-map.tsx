"use client";

import * as React from "react";

import type { Watch } from "@/lib/types";
import { fetchShape, type LatLon } from "@/lib/route-shape";

type XY = [x: number, y: number];
type Line = { from: string; to: string; points: LatLon[] };

/** Linienplan der überwachten Strecken: echter Verlauf in den Farben der Tafel, dazu nur die Endbahnhöfe.
    Darunter eine stille Grundkarte (TopPlusOpen, ohne Schlüssel), nichts zu verschieben. Ohne Verlauf kein Plan; die Liste darunter nennt dieselben Strecken. */
export function RouteMap({ watches }: { watches: Watch[] }) {
  const box = React.useRef<HTMLDivElement>(null);
  const [size, setSize] = React.useState<XY>([0, 0]);
  const [lines, setLines] = React.useState<Line[]>();

  React.useEffect(() => {
    let cancelled = false;
    Promise.all(
      watches.map(async (w): Promise<Line | null> => {
        const shape = await fetchShape(w.from_name, w.to_name).catch(
          () => null,
        );
        return shape && shape.points.length > 1
          ? { from: w.from_name, to: w.to_name, points: shape.points }
          : null;
      }),
    ).then((all) => {
      if (!cancelled) setLines(all.filter((l) => l !== null));
    });
    return () => {
      cancelled = true;
    };
  }, [watches]);

  const empty = lines?.length === 0;
  React.useEffect(() => {
    if (empty || !box.current) return;
    const o = new ResizeObserver(([e]) =>
      setSize([e.contentRect.width, e.contentRect.height]),
    );
    o.observe(box.current);
    return () => o.disconnect();
  }, [empty]);

  const plan = React.useMemo(
    () => (lines?.length && size[0] ? layout(lines, size) : null),
    [lines, size],
  );

  if (empty) return null;
  return (
    <div
      ref={box}
      className="relative h-56 overflow-hidden rounded-xl border bg-card sm:h-72"
    >
      {/* Weiß der Kachel wird zur Fläche, nachts umgekehrt: so trägt die Karte die Farben der Tafel.
          Lädt eine Kachel nicht, bleibt dort einfach die Fläche. */}
      {plan?.tiles.map((t) => (
        // eslint-disable-next-line @next/next/no-img-element -- Kartenkachel, nichts zu optimieren
        <img
          key={t.path}
          src={`${TILES}/${t.path}.png`}
          alt=""
          draggable={false}
          className="absolute max-w-none opacity-60 mix-blend-multiply grayscale select-none dark:opacity-40 dark:mix-blend-screen dark:invert"
          style={t.style}
        />
      ))}
      {plan && (
        <svg
          role="img"
          aria-label="Verlauf der überwachten Strecken"
          className="absolute inset-0 size-full animate-in duration-300 fade-in-0"
        >
          {/* erst alle Säume, dann alle Linien: so schneidet keine Strecke die andere an */}
          {["stroke-card stroke-8", "stroke-primary stroke-4"].map((cls) =>
            plan.paths.map((d, i) => (
              <path
                key={cls + i}
                d={d}
                className={cls}
                fill="none"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            )),
          )}
          {plan.stops.map((s) => (
            <React.Fragment key={s.name}>
              <circle
                cx={s.at[0]}
                cy={s.at[1]}
                r={5}
                className="fill-card stroke-primary stroke-3"
              />
              {s.label && (
                <text
                  x={s.label.x}
                  y={s.label.y}
                  textAnchor={s.label.anchor}
                  className="fill-foreground stroke-card stroke-4 text-[13px] font-semibold [paint-order:stroke]"
                >
                  {s.name}
                </text>
              )}
            </React.Fragment>
          ))}
        </svg>
      )}
      {plan && (
        <p className="absolute right-0 bottom-0 rounded-tl-md bg-card/80 px-2 py-1 text-[10px] leading-none text-muted-foreground">
          ©{" "}
          {SOURCES.map(([name, href], i) => (
            <React.Fragment key={name}>
              {i > 0 && ", "}
              <a href={href} target="_blank" rel="noreferrer">
                {name}
              </a>
            </React.Fragment>
          ))}
        </p>
      )}
    </div>
  );
}

// Bundesamt für Kartographie und Geodäsie, Kacheln als {z}/{y}/{x}
const TILES =
  "https://sgx.geodatenzentrum.de/wmts_topplus_open/tile/1.0.0/web_light_grau/default/WEBMERCATOR";
const SOURCES = [
  // Quellenvermerk wie vom BKG verlangt: Jahr des Abrufs, Lizenz, Datenquellen
  [
    `BKG ${new Date().getFullYear()}`,
    "https://sgx.geodatenzentrum.de/web_public/gdz/datenquellen/datenquellen_topplusopen.html",
  ],
  ["dl-de/by-2-0", "https://www.govdata.de/dl-de/by-2-0"],
  ["OpenStreetMap", "https://www.openstreetmap.org/copyright"],
  ["Transitous", "https://transitous.org/sources/"],
];

const PAD = 36;
const CAP = 9; // Versalhöhe bei 13 px
const GAP = 12;

/** Strecken in die Fläche einpassen (Mercator) und jedem Endbahnhof einen freien Platz für den Namen suchen */
function layout(lines: Line[], [w, h]: XY) {
  const world = lines.map((l) => l.points.map(mercator));
  const all = world.flat();
  const xs = all.map((p) => p[0]);
  const ys = all.map((p) => p[1]);
  const [x0, x1, y0, y1] = [min(xs), max(xs), min(ys), max(ys)];
  const k = Math.min(
    (w - 2 * PAD) / (x1 - x0 || 1e-9),
    (h - 2 * PAD) / (y1 - y0 || 1e-9),
  );
  const fit = ([x, y]: XY): XY => [
    w / 2 + (x - (x0 + x1) / 2) * k,
    h / 2 + (y - (y0 + y1) / 2) * k,
  ];

  const stations = new Map<string, XY>();
  lines.forEach((l, i) => {
    stations.set(l.from, fit(world[i][0]));
    stations.set(l.to, fit(world[i][world[i].length - 1]));
  });

  type Box = [x: number, y: number, w: number, h: number];
  const hit = (a: Box, b: Box) =>
    a[0] < b[0] + b[2] &&
    b[0] < a[0] + a[2] &&
    a[1] < b[1] + b[3] &&
    b[1] < a[1] + a[3];
  const taken = [...stations.values()].map(([x, y]): Box => [x - 7, y - 7, 14, 14]);
  taken.push([w - 270, h - 20, 270, 20]); // Quellenangabe

  // Verlauf als dichte Punkte (höchstens 4 px Abstand), damit Namen nicht auf der Linie landen
  const track = world.flatMap((line) => {
    const p = line.map(fit);
    return p.flatMap(([x, y], i): XY[] => {
      if (!i) return [[x, y]];
      const [a, b] = p[i - 1];
      const n = Math.ceil(Math.hypot(x - a, y - b) / 4) || 1;
      return Array.from({ length: n }, (_, j): XY => [
        a + ((x - a) * (j + 1)) / n,
        b + ((y - b) * (j + 1)) / n,
      ]);
    });
  });

  const ctx = document.createElement("canvas").getContext("2d")!;
  ctx.font = '600 13px "Rubik Variable", sans-serif';
  const stops = [...stations].map(([name, at]) => {
    const [x, y] = at;
    const tw = ctx.measureText(name).width;
    // rechts, links, darüber, darunter: erst neben der Linie, notfalls darauf; ist nirgends Platz, nur der Punkt
    const places = (
      [
        { anchor: "start", x: x + GAP, y: y + CAP / 2, left: x + GAP },
        { anchor: "end", x: x - GAP, y: y + CAP / 2, left: x - GAP - tw },
        { anchor: "middle", x, y: y - GAP, left: x - tw / 2 },
        { anchor: "middle", x, y: y + GAP + CAP, left: x - tw / 2 },
      ] as const
    )
      .map((l) => ({
        ...l,
        box: [l.left, l.y - CAP - 3, tw, CAP + 6] as Box,
      }))
      .filter(
        ({ box: b }) =>
          b[0] >= 8 &&
          b[0] + tw <= w - 8 &&
          b[1] >= 4 &&
          b[1] + b[3] <= h - 4 &&
          !taken.some((t) => hit(b, t)),
      );
    const label =
      places.find((l) => !track.some(([a, b]) => hit([a - 2, b - 2, 4, 4], l.box))) ??
      places[0];
    if (label) taken.push(label.box);
    return { name, at, label };
  });

  const paths = world.map(
    (line) =>
      "M" +
      line
        .map(fit)
        .map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`)
        .join("L"),
  );
  return { paths, stops, tiles: tiles(fit, k, [w, h]) };
}

/** Kacheln, die die Fläche füllen, in der Zoomstufe, die dem Maßstab am nächsten kommt */
function tiles(fit: (p: XY) => XY, k: number, [w, h]: XY) {
  const world = 2 * Math.PI * k; // Breite der ganzen Welt in px
  const z = Math.max(0, Math.min(18, Math.round(Math.log2(world / 256))));
  const n = 2 ** z;
  const side = world / n;
  const [ox, oy] = fit([-Math.PI, -Math.PI]);
  // auf ganze Pixel gerundete Kanten: sonst blitzen Fugen zwischen den Kacheln auf
  const edge = (o: number, i: number) => Math.round(o + i * side);
  const out = [];
  for (let x = Math.floor(-ox / side); x * side + ox < w; x++)
    for (let y = Math.max(0, Math.floor(-oy / side)); y < n && y * side + oy < h; y++)
      out.push({
        path: `${z}/${y}/${((x % n) + n) % n}`,
        style: {
          left: edge(ox, x),
          top: edge(oy, y),
          width: edge(ox, x + 1) - edge(ox, x),
          height: edge(oy, y + 1) - edge(oy, y),
        },
      });
  return out;
}

// nicht Math.min(...werte): ein Verlauf hat leicht zu viele Punkte für Argumente
const min = (v: number[]) => v.reduce((a, b) => (b < a ? b : a));
const max = (v: number[]) => v.reduce((a, b) => (b > a ? b : a));

function mercator([lat, lon]: LatLon): XY {
  const r = Math.PI / 180;
  return [lon * r, -Math.log(Math.tan(Math.PI / 4 + (lat * r) / 2))];
}
