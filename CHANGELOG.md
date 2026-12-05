# Changelog

## 2026.12.7
- „Essen heute“ zeigt am Wochenende „Wochenende“ statt „Keine Daten“.
- „Bestellfrist läuft ab“: Attribut `tage` enthält je Tag die angebotenen Gerichte (`menues`), z. B. für Benachrichtigungen.

## 2026.12.6
- Fehlerbehebung (korrigiert 2026.12.5): Bei gleichnamigen Cookies wird – wie im Browser – das domainweite Sitzungs-Cookie (`kitafino.de`) gesendet, nicht das zusätzliche Host-Cookie. 2026.12.5 hatte keine Wirkung, weil aiohttp ohnehin schon das Host-Cookie sendete.

## 2026.12.5
- Fehlerbehebung: Kitafino setzt das Sitzungs-Cookie `PHPSESSID` mehrfach (Login-Host, ganze Domain, Bestell-Host). Pro Anfrage wird jetzt das Cookie des angefragten Hosts gesendet. Vermutlich ging bisher die Sitzung des Login-Servers mit, sodass die Bestellseite jedes Mal einen neuen Login verlangte.

## 2026.12.4
- Cookies werden unverändert zurückgesendet (wie im Browser). aiohttp setzt Cookie-Werte mit Sonderzeichen sonst in Anführungszeichen – vermutete Ursache dafür, dass Kitafino die Sitzung nicht hält.
- Folgewoche: Nach einem Fehlversuch wird erst nach dem eingestellten Intervall erneut versucht, nicht bei jedem Abruf.
- Status-Sensor: neues Attribut `cookies` (nur Namen und Domains, keine Werte) zur Diagnose.

## 2026.12.3
- Fehlerbehebung: Die Bestellseite wird unter der Adresse abgerufen, die Kitafino nach dem Login tatsächlich liefert, statt unter einer fest angenommenen. Die Seite direkt nach dem Login wird als aktuelle Woche verwendet.
- Fehlerbehebung: Hält Kitafino die Sitzung nicht, gilt das nicht mehr als falsches Passwort. Es öffnet sich kein Dialog zur erneuten Anmeldung; der Status-Sensor zeigt „Sitzung nicht gehalten“.
- Kein schneller Setup-Neuversuch mehr: Scheitert der erste Abruf, startet die Integration trotzdem und versucht es erst im normalen Abrufintervall erneut (keine Login-Serie).
- Status-Sensor: neue Attribute `portal_host` (Adresse der Bestellseite) und `folgewoche_fehler`.

## 2026.12.2
- Manifest: Kategorie für die Integrationsübersicht ergänzt (HACS-Prüfung).

## 2026.12.1
- Erste Version: rein lesende Integration für das Kitafino-Elternportal.
- Sensoren für Guthaben, Essen heute, nächster Essenstag, offene Bestelltage, nächste Bestell- und Stornofrist, bestellte Tage der Woche.
- Binärsensoren: heute bestellt, nächster Essenstag bestellt, Guthaben niedrig, Bestellfrist läuft ab.
- Kalender „Speiseplan“ und Button „Jetzt aktualisieren“ (höchstens alle 5 Minuten).
- Account schonend: Session wird weiterverwendet, Folgewoche nur alle paar Stunden, bei falschem Passwort keine weiteren Anmeldeversuche.
- Neustartsicher: letzter Datenstand wird gespeichert und steht nach einem Neustart sofort zur Verfügung.
