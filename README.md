# Kitafino für Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz)
[![Version](https://img.shields.io/github/v/release/wuschel1337/ha-kitafino?label=Version)](https://github.com/wuschel1337/ha-kitafino/releases)
[![CI](https://github.com/wuschel1337/ha-kitafino/actions/workflows/ci.yml/badge.svg)](https://github.com/wuschel1337/ha-kitafino/actions/workflows/ci.yml)
[![Lizenz: MIT](https://img.shields.io/badge/Lizenz-MIT-green.svg)](LICENSE)

Zeigt Guthaben, Speiseplan, Bestellungen und Fristen aus dem Kitafino-Elternportal in Home Assistant an. Die Integration liest nur. Sie bestellt und storniert nichts.

## Funktionen

- Guthaben mit Warnung, wenn es knapp wird
- Was heute und am nächsten Essenstag bestellt ist
- Offene Bestelltage und die nächste Bestell- und Stornofrist
- Speiseplan als Kalender, ein Termin pro Essenstag
- Werte bleiben nach einem Neustart erhalten und sind sofort da
- Ist Kitafino nicht erreichbar, behalten die Entitäten ihren letzten Stand

## Voraussetzungen

- Home Assistant ab Version 2025.1
- [HACS](https://hacs.xyz/docs/use/) für die einfache Installation (ohne HACS geht es auch manuell, siehe unten)
- Zugangsdaten für das Kitafino-Elternportal, also die Anmeldung, mit der du auch auf kitafino.de Essen bestellst. Bei mehreren Kindern die Daten jedes Kindes.

## Installation

### Über HACS (empfohlen)

[![In HACS öffnen](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=wuschel1337&repository=ha-kitafino&category=integration)

1. Auf den Button klicken oder in HACS oben rechts über ⋮ → *Benutzerdefinierte Repositories* die Adresse `https://github.com/wuschel1337/ha-kitafino` mit dem Typ *Integration* hinzufügen.
2. *Kitafino* installieren.
3. Home Assistant neu starten.

### Manuell

1. Den Ordner `custom_components/kitafino` aus diesem Repository nach `config/custom_components/` kopieren.
2. Home Assistant neu starten.

## Einrichtung

[![Integration hinzufügen](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=kitafino)

*Einstellungen → Geräte & Dienste → Integration hinzufügen → Kitafino* und die Zugangsdaten des Elternportals eingeben. Kitafino hat einen Login pro Kind, deshalb pro Kind einen eigenen Eintrag anlegen.

Unter *Konfigurieren* lässt sich danach einstellen:

| Option | Standard |
|---|---|
| Abrufintervall aktuelle Woche | 45 Minuten (30–240) |
| Folgewoche abrufen alle | 6 Stunden |
| Warnschwelle Guthaben | 10 € |
| Vorlauf für die Fristwarnung | 24 Stunden |

## Nutzung

`<kind>` ist der Vorname, mit dem der Eintrag angelegt wurde.

| Entität | Inhalt |
|---|---|
| `sensor.kitafino_<kind>_guthaben` | Kontostand in € |
| `sensor.kitafino_<kind>_essen_heute` | bestelltes Gericht, „Nicht bestellt“ oder ein Hinweis wie „Studientag“ |
| `sensor.kitafino_<kind>_nachster_essenstag` | dasselbe für den nächsten Tag mit Angebot |
| `sensor.kitafino_<kind>_offene_bestelltage` | Tage mit Angebot, an denen noch nichts bestellt ist |
| `sensor.kitafino_<kind>_nachste_bestellfrist` | nächste Bestellfrist für einen offenen Tag |
| `sensor.kitafino_<kind>_nachste_stornofrist` | nächste Stornofrist eines bestellten Tages |
| `sensor.kitafino_<kind>_bestellte_tage_woche` | bestellte Tage der Woche, alle Tage und Kosten als Attribut |
| `binary_sensor.kitafino_<kind>_heute_bestellt` | heute ist Essen bestellt |
| `binary_sensor.kitafino_<kind>_nachster_essenstag_bestellt` | nächster Essenstag ist bestellt |
| `binary_sensor.kitafino_<kind>_guthaben_niedrig` | Guthaben unter der Warnschwelle |
| `binary_sensor.kitafino_<kind>_bestellfrist_lauft_ab` | eine Bestellfrist läuft bald ab |
| `calendar.kitafino_<kind>_speiseplan` | Speiseplan mit Menüs und Fristen |
| `button.kitafino_<kind>_jetzt_aktualisieren` | sofort abrufen (höchstens alle 5 Minuten) |
| `sensor.kitafino_<kind>_status` | ok oder der Grund, warum der Abruf nicht geklappt hat |

Tipp für Automationen: Bei Binärsensoren `from: "off"` und `to: "on"` angeben. Dann löst ein Neustart nichts aus.

## Probleme

| Status | Bedeutung |
|---|---|
| Anmeldung abgelehnt | Zugangsdaten falsch. Es gibt keine weiteren Versuche, HA fragt nach neuen Daten. |
| nicht erreichbar | Kitafino antwortet nicht. Die letzten Werte bleiben stehen. |
| `parse_error` | Kitafino hat vermutlich die Seite umgebaut. Bitte ein Issue anlegen. |

Kitafino wird schonend abgefragt: die aktuelle Woche alle 45 Minuten, die Folgewoche alle 6 Stunden, und die Anmeldung wird wiederverwendet. Ein Captcha wird erkannt und nicht umgangen.

## Entwicklung

```bash
pip install -r requirements-dev.txt
pytest
```

Die Tests laufen gegen nachgebaute Seiten in `tests/fixtures`.

## Hinweise

Kitafino hat keine offizielle Schnittstelle. Die Integration liest die Bestellseite so, wie ein Browser sie sieht. Zugangsdaten gehen nur per HTTPS an kitafino.de und tauchen nie im Log auf.

Privates Projekt ohne Verbindung zu Kitafino. Nutzung mit dem eigenen Konto und auf eigenes Risiko. Lizenz: MIT.
