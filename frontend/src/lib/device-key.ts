// „Auf diesem Gerät merken“: Profilschlüssel als nicht exportierbarer CryptoKey in IndexedDB.
// Die Seite kann damit ver- und entschlüsseln, die Schlüsselbytes gibt der Browser nie heraus.
// Weg bei Abmelden, Sperren, Profil/Konto löschen (profile.ts) oder Browserdaten löschen.

type Stored = { userId: number; key: CryptoKey };

const DB = "fuck-db";
const STORE = "keys";
const ID = "profile";

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE);
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function run<T>(
  mode: IDBTransactionMode,
  f: (s: IDBObjectStore) => IDBRequest,
): Promise<T> {
  const db = await open();
  try {
    return await new Promise<T>((resolve, reject) => {
      const req = f(db.transaction(STORE, mode).objectStore(STORE));
      req.onsuccess = () => resolve(req.result as T);
      req.onerror = () => reject(req.error);
    });
  } finally {
    db.close();
  }
}

/** Kopie des Schlüssels ablegen, die sich nicht mehr auslesen lässt */
export async function rememberKey(
  userId: number,
  dek: CryptoKey,
): Promise<void> {
  const raw = await crypto.subtle.exportKey("raw", dek);
  const key = await crypto.subtle.importKey("raw", raw, "AES-GCM", false, [
    "encrypt",
    "decrypt",
  ]);
  await run("readwrite", (s) => s.put({ userId, key } satisfies Stored, ID));
}

export async function rememberedKey(userId: number): Promise<CryptoKey | null> {
  if (typeof indexedDB === "undefined") return null;
  const s = await run<Stored | undefined>("readonly", (st) => st.get(ID)).catch(
    () => undefined,
  );
  return s && s.userId === userId ? s.key : null;
}

export async function forgetKey(): Promise<void> {
  if (typeof indexedDB === "undefined") return;
  await run("readwrite", (s) => s.delete(ID)).catch(() => {});
}
