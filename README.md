# TARIQ Telefonie

Eigenständiges Repository für die Telefonie-Plattform der TARIQ IT Consulting: Asterisk-PBX mit Telekom-Anbindung, Webverwaltung mit Browser-Telefon und native Telefon-App.

## Aufbau
- **Telefonanlage:** Asterisk mit PJSIP (`asterisk/`, `compose.asterisk.yml`), Telekom-Anbindung über den Friedberger Anschluss und WireGuard (`friedberg-gateway/`)
- **Webverwaltung:** Node-Server `server.mjs` mit Oberfläche unter `public/` (Container `telefonie-web` in `compose.web.yml`, nur über VPN erreichbar)
- **Browser-Telefon:** Anrufen und Annehmen direkt im Browser (`public/phone.js`, `phone-service.mjs`)
- **Mobile App:** Flutter-App für Android und iOS (`mobile/`)
- **Host-Helfer:** Status, Rufziele, Öffnungszeiten, Ansagen und Anrufliste (`deployment/`)

## Funktionen der Webverwaltung
- Übersicht mit Live-Status von Telekom-Registrierungen, Nebenstellen, Asterisk AMI und WireGuard
- Drei Firmenrufnummern mit eigener Bezeichnung
- Weiterleitungen je Firma: interne Nebenstelle, Browser-Telefon oder externe deutsche Rufnummer
- Öffnungszeiten je Firma inklusive „Heute geschlossen“ und eigener Geschlossen-Ansage (deutsche Sprachausgabe mit Piper)
- Anrufliste mit Filtern, Suche und Zeitraum (letzte 90 Tage)
- Telefonzugänge für Mitarbeiter mit fester Firmennummer, Halten mit Wartemusik oder Ansage, Vermittlung
- Export der Einstellungen als JSON (ohne Passwörter und Audiodateien)

Details zu den einzelnen Bereichen stehen in `deployment/*.md` und `docs/`.

## Offen
- Regeln für „Besetzt“ und „Nicht gemeldet“
- Feiertage und Urlaubszeiträume bei den Öffnungszeiten
- Anrufaufzeichnung und Voicemail

## Entwicklung und Prüfung

```sh
node --test tests/*.mjs
python3 -m pytest tests
```

`tests/test-speech-runtime.mjs` benötigt eine lokale Piper-Installation und schlägt ohne sie fehl.

## Sicherheit und Betrieb
- Keine SIP-Passwörter, Telekom-Zugangsdaten, API-Tokens oder Anrufdaten ins Repository.
- Keine ungeschützten SIP-/Administrationsports öffentlich freigeben.
- PBX getrennt von den produktiven Webanwendungen betreiben.
- Statusdaten werden nie simuliert: Unbekannte Werte zeigt die Oberfläche als unbekannt an.
- Für Betrieb: sichere Updates, Backups, Firewall- und Notrufkonzept.
