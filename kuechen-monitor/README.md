# Küchen-Monitor

Holt in festen Abständen ein Standbild von den Kameras, lässt es von Claude auf Hygiene prüfen und zeigt
Sauberkeitswert, Warnungen und Verlauf in einem Dashboard. Es gibt keine Gesichtserkennung, keine
Anwesenheitserfassung und keinen Ton.

- **Während des Betriebs** (`aktiv_von` bis `aktiv_bis`): Prüfung alle `intervall_sekunden`. Gewarnt wird erst,
  wenn ein Verstoß `bestaetigungen`-mal hintereinander zu sehen ist.
- **Nach Feierabend:** Pause, denn vor der Reinigung ist Schmutz normal.
- **Morgenkontrolle** (`morgenkontrolle_um`): ein Bild je Kamera nach der Reinigung, mit Zusammenfassung.

## Voraussetzungen

Ein Rechner im selben Netzwerk, der durchläuft (Mini-PC, Raspberry Pi), mit Python 3.10+ und `ffmpeg`,
und ein Zugang zur Claude API.

## Reolink Home Hub (Mini) vorbereiten

1. Hub auf die neueste Firmware bringen.
2. In der Reolink-App beim Hub: Einstellungen > Netzwerk > Erweitert > **RTSP** einschalten.
3. Im Router dem Hub eine feste IP-Adresse geben.
4. Adresse je Kamera: `rtsp://admin:PASSWORT@IP-DES-HUBS:554/Preview_01_main`, zweite Kamera `Preview_02_main` usw.
   Sonderzeichen im Passwort müssen kodiert werden, z. B. `@` als `%40` und `#` als `%23`.
   Zum Testen die Adresse in VLC öffnen (Medien > Netzwerkstream).

**Akku-Kameras:** Jeder Abruf weckt die Kamera und kostet Akku. Dann `"intervall_sekunden": 0` setzen, so läuft
nur die Morgenkontrolle, oder die Kamera dauerhaft mit Strom versorgen.

## Installation

```bash
cd kuechen-monitor
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp config.example.json config.json      # Kameras und Zeiten anpassen
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
export KUECHE_PASSWORT='mindestens-10-Zeichen'
.venv/bin/python monitor.py
```

Dashboard: `http://IP-DES-RECHNERS:8080`, Benutzer `kueche`. Nur im eigenen Netzwerk verwenden, keinen Port im
Router freigeben: Die Verbindung ist nicht verschlüsselt.

Ein einzelnes Foto prüfen, ohne Kamera:

```bash
.venv/bin/python monitor.py --foto foto.jpg --kamera Pizzastation
```

## Einstellungen je Kamera

| Feld | Bedeutung |
|---|---|
| `pruefungen` | `maske`, `handschuhe`, `arbeitsflaeche`, `boden` |
| `besonderheiten` | Was hier normal ist, z. B. gesprenkelter Granit. Verringert Fehlalarme. |
| `ausblenden` | Bereiche, die vor dem Speichern und Versenden geschwärzt werden: `[links, oben, Breite, Höhe]` als Anteil von 0 bis 1. `[[0, 0, 0.3, 0.5]]` schwärzt links oben. Für Gastraum, Kasse und Garderobe. |

`ntfy_url`: optional Push-Nachrichten aufs Handy über die App [ntfy](https://ntfy.sh). Ein langes, zufälliges Thema
wählen, denn wer es kennt, liest mit. Es wird nur Text verschickt, kein Bild.

## Kosten

Grobe Schätzung: etwa 0,02 US-Dollar je Bild. 4 Kameras alle 5 Minuten über 13,5 Stunden sind rund 650 Bilder,
also etwa 13 US-Dollar am Tag. Alle 30 Minuten sind es etwa 2 US-Dollar, nur die Morgenkontrolle kostet unter
0,10 US-Dollar. Die echten Werte stehen in der Claude Console.

## Vor dem echten Einsatz: Datenschutz

Das ist keine Rechtsberatung. Kameras an Arbeitsplätzen sind in der EU streng geregelt. Bitte vorab mit einer
Datenschutzfachperson klären:

- Zweck und Rechtsgrundlage, Datenschutz-Folgenabschätzung, Information der Mitarbeitenden, gegebenenfalls
  Betriebsrat. Ein Schild „Videoüberwachung“ allein reicht dafür in der Regel nicht.
- Bilder werden zur Analyse an Anthropic (USA) übertragen und dort nach dem verwendeten Modell bis zu 30 Tage
  aufbewahrt. Dafür ist ein Auftragsverarbeitungsvertrag nötig.
- Am schonendsten sind Bilder ohne Personen: nur Flächen und Boden prüfen, Morgenkontrolle erst nach dem Ende der
  Reinigung. Die Ergebnisse nicht zur Leistungskontrolle einzelner Personen verwenden.

Lokal werden Bilder nach 72 Stunden und der Verlauf nach 90 Tagen gelöscht (einstellbar).

## Grenzen

Die Analyse kann sich irren und ersetzt keine Hygienekontrolle und kein HACCP. Mit „Stimmt“ und „Fehlalarm“ im
Dashboard lässt sich messen, wie zuverlässig sie im eigenen Betrieb ist.

Tests: `.venv/bin/pip install pytest && .venv/bin/python -m pytest`
