# Account-System

Plan für den Mehrnutzerbetrieb (nur für Freunde). Gebaut: Schritte 1 bis 3 (siehe unten).

## Was Nutzer erleben

### 1. Einladung und Konto anlegen (einmalig, ca. 3 min)

- Der Admin verschickt einen Einladungslink. Ohne Einladung ist keine Registrierung möglich.
- Konto anlegen = **Passkey** erstellen (Fingerabdruck / Face ID). Kein Passwort, keine Bestätigungsmail.
- Profil ausfüllen: Name, Adresse, IBAN, D-Ticket-Vertragsnummer, E-Mail. Das Profil wird **im Browser verschlüsselt**, bevor es den Server erreicht.
- Recovery-Code anzeigen („Screenshot machen oder aufschreiben“).
- Strecken anlegen (wie bisher).

### 2. Im Alltag: nichts tun

Die App überwacht die Strecken automatisch.

### 3. Einmal im Monat (ca. 1 min)

- App öffnen, Prüfliste durchgehen: ✓ / ✗.
- „Bestätigen und senden“ antippen, mit dem Passkey bestätigen.
- Der Antrag wird über das zentrale Gmail-Konto verschickt:
  - **Reply-To** ist die eigene E-Mail: Antworten der DB landen direkt beim Nutzer.
  - **CC an die eigene E-Mail** (Option, standardmäßig an): Die DB sieht, dass der Antragsteller selbst beteiligt ist und der Antrag legitim ist. Außerdem kann der Nutzer bei Rückfragen privat und direkt aus dem eigenen Postfach antworten. Die Kopie dient zugleich als Nachweis, dass der Antrag verschickt wurde.

### 4. Neues Gerät

- Der Passkey ist über iCloud oder Google synchronisiert: einfach einloggen.
- Passkey weg → Recovery-Code.
- Beides weg → Profil neu eingeben. Strecken und Verlauf bleiben erhalten.

### 5. Konto löschen

Ein Klick, alles weg, keine Datenreste.

## Was im Hintergrund passiert

| Daten | Speicherung | Lesbar für |
|---|---|---|
| **Profil** (Name, Adresse, IBAN, Vertragsnummer, E-Mail) | verschlüsselt, Schlüssel per Passkey-PRF bzw. Recovery-Code | nur den Nutzer, in seinem Browser |
| Strecken, Fahrten, ✓/✗ | Klartext | Server und Admin |
| Passkey | nur öffentlicher Schlüssel | unkritisch |

### Versand

1. Der Browser entschlüsselt das Profil und füllt das PDF aus.
2. Der Passkey signiert „Antrag Monat X, Hash des PDFs Y“.
3. Der Server prüft die Signatur. Ohne gültige Signatur verschickt er nichts.
4. Der Server verschickt das PDF per Gmail-API, mit Reply-To und (optional) CC an den Nutzer.
5. Das PDF und die E-Mail-Adresse liegen nur während des Versands im Arbeitsspeicher. Gespeichert wird nur „Monat X versendet“.

### Bei einem Einbruch ins Backend

- Der Angreifer sieht nur Chiffretext und Strecken.
- Er kann keine Anträge auslösen, weil die Passkey-Signatur fehlt.
- Er kann kein bösartiges Frontend unterschieben, weil das Frontend getrennt auf GitHub Pages liegt.

## Für den Admin

- **Gmail-API:** Die OAuth-App muss in der Google Cloud Console auf **„In Produktion“** stehen, nicht auf „Testing“. Im Testmodus läuft das Refresh-Token nach 7 Tagen ab, und der Monatsversand scheitert still. Eine Prüfung durch Google ist nicht nötig, weil nur das eigene Konto die App nutzt; einmal durch die Warnung „App nicht überprüft“ klicken.
- Das Refresh-Token liegt nur als Railway-Env-Variable vor, nie im Repo.
- Entfällt: Basic-Auth, das Passwort im localStorage und das Profil aus den `USER_*`-Env-Variablen. Das bisherige Profil wird einmalig ins neue System umgezogen.

## Reihenfolge beim Bauen

1. ✓ Passkey-Login und Einladungslinks (ersetzt Basic-Auth). PRF wird beim Anlegen schon angefragt, für Schritt 3.
2. ✓ Strecken und Fälle pro Nutzer, dazu „Konto löschen“. Bestehende Daten (und bis Schritt 3 das Profil aus
   `USER_*`) gehören dem ersten Admin. Gleiche Strecke bei zwei Nutzern = zwei Abfragen an die Bahn-API.
3. ✓ Verschlüsseltes Profil mit Recovery-Code (`frontend/src/lib/vault.ts`): zufälliger Profilschlüssel
   (AES-GCM), verpackt je Passkey (PRF → HKDF) und mit dem Recovery-Code (160 Bit, Crockford-Base32).
   Der Server sieht nur Chiffretext und einen Hash eines aus dem Code abgeleiteten Werts (Login per Code →
   neuer Passkey). Passkeys ohne PRF: Entsperren nur mit dem Recovery-Code. Der Umzug des alten Profils
   läuft über die Konto-Seite (einmalig `GET /api/profile/legacy`), danach `USER_*` löschen.
   Offen: „Beides weg“ ohne Login (Admin müsste das Konto neu verknüpfen); mit Login geht „Profil neu eingeben“.
4. PDF im Browser, signierte Bestätigung, Gmail-Versand mit Reply-To und CC
