# Changelog

## 2026.12.2
- Manifest: Kategorie für die Integrationsübersicht ergänzt (HACS-Prüfung).

## 2026.12.1
- Erste Version: rein lesende Integration für das Kitafino-Elternportal.
- Sensoren für Guthaben, Essen heute, nächster Essenstag, offene Bestelltage, nächste Bestell- und Stornofrist, bestellte Tage der Woche.
- Binärsensoren: heute bestellt, nächster Essenstag bestellt, Guthaben niedrig, Bestellfrist läuft ab.
- Kalender „Speiseplan“ und Button „Jetzt aktualisieren“ (höchstens alle 5 Minuten).
- Account schonend: Session wird weiterverwendet, Folgewoche nur alle paar Stunden, bei falschem Passwort keine weiteren Anmeldeversuche.
- Neustartsicher: letzter Datenstand wird gespeichert und steht nach einem Neustart sofort zur Verfügung.
