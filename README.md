# Kitafino für Home Assistant

Diese Integration bindet das Kitafino-Elternportal (Schul- und Kita-Essen) **nur lesend** in Home Assistant ein: Guthaben, Speiseplan, Bestellungen und Fristen als Sensoren, Binärsensoren und Kalender.

> Die Integration bestellt und storniert nie. Sie ruft ausschließlich die Bestellseite ab, so wie ein Browser.

Versionen und Änderungen: siehe [CHANGELOG](CHANGELOG.md).

## Funktionen

| Entität | Inhalt |
|---|---|
| `sensor.kitafino_<kind>_guthaben` | Kontostand in € (+ Kitafinos eigener Hinweis „Guthaben bald aufgebraucht“) |
| `sensor.kitafino_<kind>_essen_heute` | bestelltes Gericht / „Nicht bestellt“ / Hinweis wie „Studientag – kein Essensangebot“; alle Menüs als Attribut |
| `sensor.kitafino_<kind>_nachster_essenstag` | dasselbe für den nächsten Tag mit Angebot |
| `sensor.kitafino_<kind>_offene_bestelltage` | Anzahl Tage mit Angebot, nichts bestellt, Frist noch offen |
| `sensor.kitafino_<kind>_nachste_bestellfrist` | Zeitstempel der nächsten Bestellfrist für einen noch offenen Tag |
| `sensor.kitafino_<kind>_nachste_stornofrist` | Zeitstempel der nächsten Stornofrist eines bestellten Tages |
| `sensor.kitafino_<kind>_bestellte_tage_woche` | bestellte Tage der Woche (am Wochenende die kommende Woche); Attribute: alle Tage + Kosten |
| `binary_sensor.kitafino_<kind>_heute_bestellt` | heute Essen bestellt |
| `binary_sensor.kitafino_<kind>_nachster_essenstag_bestellt` | nächster Essenstag bestellt |
| `binary_sensor.kitafino_<kind>_guthaben_niedrig` | Guthaben unter Schwelle (Option) oder Kitafino warnt |
| `binary_sensor.kitafino_<kind>_bestellfrist_lauft_ab` | ein offener Tag hat seine Bestellfrist in den nächsten X Stunden (Option) |
| `calendar.kitafino_<kind>_speiseplan` | ein Ganztagestermin pro Essenstag mit Menüs und Fristen |
| `button.kitafino_<kind>_jetzt_aktualisieren` | manuell aktualisieren (höchstens alle 5 Minuten) |
| `sensor.kitafino_<kind>_status` / `…_letzte_aktualisierung` | Diagnose: ok, gespeicherter Stand, Anmeldung abgelehnt, nicht erreichbar, Seite nicht lesbar |

Die genauen Entity-IDs hängen vom Vornamen des Kindes ab, mit dem der Eintrag angelegt wird.

## Account schonen

- **Wenige Abfragen:** Die aktuelle Woche wird standardmäßig alle 45 Minuten abgerufen, die Folgewoche nur alle 6 Stunden. Beides lässt sich in den Optionen einstellen (mindestens 30 Minuten).
- **Session wird weiterverwendet:** Neu angemeldet wird nur, wenn Kitafino die Session beendet hat. 45 Minuten liegen unter der Session-Laufzeit von 3600 s, deshalb sind kaum neue Logins nötig.
- **Falsches Passwort:** Es gibt **keine** weiteren Anmeldeversuche. HA zeigt stattdessen den Dialog zur erneuten Anmeldung.
- **Captcha** wird erkannt und nicht umgangen.
- Zeitabhängige Werte (heute, Fristen) rechnet HA lokal alle 5 Minuten und um Mitternacht neu, ohne dafür Kitafino abzufragen.

## Neustartsicher

- Der letzte Datenstand liegt in `.storage/kitafino.<entry_id>`. Nach einem Neustart sind alle Werte sofort da, der Abruf läuft im Hintergrund.
- Ist Kitafino nicht erreichbar, behalten die Entitäten den letzten Stand und werden nicht `unavailable`. Nur der Status-Sensor zeigt den Fehler. Das verhindert Fehlauslöser in Automationen.

## Installation

**HACS:** HACS → Benutzerdefinierte Repositories → `https://github.com/wuschel1337/ha-kitafino`, Kategorie *Integration*. Danach installieren und HA neu starten.

**Manuell:** `custom_components/kitafino` nach `config/custom_components/` kopieren und HA neu starten.

Danach unter *Einstellungen → Geräte & Dienste → Integration hinzufügen → Kitafino* die Zugangsdaten eingeben. Pro Kind einen Eintrag anlegen, denn Kitafino hat einen Login pro Kind.

## Optionen

| Option | Standard |
|---|---|
| Abrufintervall aktuelle Woche | 45 min (30–240) |
| Folgewoche abrufen alle | 6 h |
| Warnschwelle Guthaben | 10 € |
| Vorlauf Bestellfrist-Warnung | 24 h |

## Automationen

Für Trigger auf Binärsensoren `from: "off"` und `to: "on"` angeben. Dann löst ein Neustart (Wechsel von „kein Zustand“) nichts aus.

## Technik

- Login: `auth.kitafino.de/sys_k2/index.php?action=do_login` (Formular inklusive versteckter Felder)
- Daten: `user.kitafino.de/sys_k2/index.php?action=bestellen[&kw_ts=…]` (HTML, wird mit BeautifulSoup ausgelesen)
- Eigener Cookie-Jar pro Eintrag; Passwort und Cookies landen nie im Log oder in der Diagnose.
- Zugangsdaten gehen nur per HTTPS an `kitafino.de` und dessen Subdomains. Weiterleitungen beim Login werden einzeln geprüft; zeigt eine nach außen, wird abgebrochen.

Kitafino bietet keine offizielle API. Ändert Kitafino das Seitenlayout, zeigt der Status-Sensor `parse_error`. Die zuletzt bekannten Werte bleiben dann erhalten. Eine Woche ohne Essensangebot (z. B. Ferien) gilt nicht als Fehler, solange die Wochennavigation vorhanden ist.

## Entwicklung

```bash
pip install -r requirements-dev.txt
pytest
```

Die Tests laufen gegen synthetische Seiten in `tests/fixtures`. Echte Seiten (nicht ins Repo!) lassen sich mit `KITAFINO_REAL_HTML_DIR=/pfad pytest` zusätzlich prüfen.

## Hinweis

Das ist ein privates, inoffizielles Projekt ohne Verbindung zu Kitafino. Nutzung nur mit dem eigenen Konto und auf eigenes Risiko.

## Lizenz

MIT
