import type { Question } from "@/lib/types";

/** Frage-id -> gewählte Antwort-id */
export type Answers = Record<string, string>;

const chosen = (q: Question, a: Answers) =>
  q.options.find((o) => o.id === a[q.id]);

/** Fragen, die gerade feststehen. Was eine Antwort neu eröffnet, kommt unten dazu. */
export function openQuestions(roots: Question[], answers: Answers): Question[] {
  const out = [...roots];
  for (let i = 0; i < out.length; i++) // wächst beim Durchlaufen
    out.push(...(chosen(out[i], answers)?.next ?? []));
  return out;
}

export const allAnswered = (roots: Question[], answers: Answers) =>
  openQuestions(roots, answers).every((q) => chosen(q, answers));

/** Antwort setzen. Bei einer anderen Wahl fällt alles weg, was an der alten hing; übrig bleiben nur
    Antworten auf Fragen, die es noch gibt. */
export function answer(
  roots: Question[],
  answers: Answers,
  q: Question,
  option: string,
): Answers {
  if (answers[q.id] === option) return answers;
  const below = new Set<string>();
  const collect = (x: Question) =>
    x.options.forEach((o) =>
      o.next?.forEach((n) => {
        below.add(n.id);
        collect(n);
      }),
    );
  collect(q);
  const kept = Object.entries(answers).filter(([id]) => !below.has(id));
  const next = { ...Object.fromEntries(kept), [q.id]: option };
  const open = new Set(openQuestions(roots, next).map((x) => x.id));
  return Object.fromEntries(Object.entries(next).filter(([id]) => open.has(id)));
}
