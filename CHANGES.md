# 2.1.0 (2026-12-23) – Diagramme laden die letzten 24 h aus der Station

- Neu: `GET /api/history` gibt das 24-h-Log (eigener Sensor + ein Partner) als JSON aus.
- Die Übersicht lädt es einmal beim Öffnen; danach kommen die Live-Werte dazu.
- Voraussetzung: 24-h-Log eingeschaltet, empfohlen 60 s. Nur RAM, nach einem Neustart leer.

# 2.0.0 (2026-12-23) – Web-UI im Layout der Core2-Vorlage, UIFlow2 2.5.6

- Oberfläche aus `core2-vorlage`: Kopfzeile mit Status und Seiten-Symbolen, Burger-Menü, Deutsch/Englisch,
  hell/dunkel, Farbschema blau/rot, Skalierung. Seiten: `web/overview.html`, `web/settings.html`.
- Nicht übernommen: Anmeldung und HTTPS. Core2, Tab5 und dc-monitor lesen weiter offen per http.
- `/api/status`, `/api/buffer`, `/buffer.csv`, `/log.csv`, `/recalibrate` unverändert.
- Chart.js ersetzt durch eigenes Diagramm (`ui-common.js`), spart 69 KB Flash.
- Das WLAN-Passwort steht nicht mehr im HTML der Einstellungen; leeres Feld = unverändert.
- Umlaute im Gerätenamen werden richtig gespeichert; `config.json` wird atomar geschrieben.
- Kopierskript: Module als .mpy, CSS/JS gebündelt und .gz, alles flach in `/flash/web` (jeder Ordner kostet 8 KB).
- PC-Test: `STAGE=/tmp/stage bash copy_to_nanoc6_bme688.sh && python3 pc/run_pc.py /tmp/stage`

UIFlow2 neu flashen löscht `config.json` (vorher sichern) und bringt eine `/flash/boot.py` mit, die im
Startmenü bleibt; das Kopierskript entfernt sie. Dateisystem ab 2.5.6: 516 KB (vorher 564 KB).

Die Abschnitte unten beschreiben frühere Stände; die alten Dateien `web_*.html`, `app.js`, `chart.min.js.gz`
und `logo-*.png` sind entfernt.

---

# NanoC6 BME688 Station – neues Web-UI + optionales RAM-Log

Geänderte Dateien (alle nach /flash kopieren, danach Neustart):

    web_head.html  web_dash.html  web_settings.html  web_tail.html  app.js
    webserver.py   main.py        config.py

Unverändert bleiben u. a. datalog.py, iaq.py, bme680.py, led.py, wifi_manager.py, chart.min.js.gz.
Beispiel: `for f in web_head.html web_dash.html web_settings.html web_tail.html app.js webserver.py main.py config.py; do mpremote connect /dev/ttyACM0 resume cp $f :; done`

## Design
- Gleiche Optik wie Core2 / Raum-Monitor / dc-monitor: Hell- und Dunkelmodus automatisch,
  Karten, Messwert-Kacheln, Status-Pillen mit Symbol + Text.
- Diagramme: Farbe folgt der Station – Lokal blau, Remote orange gestrichelt, Differenzdruck grün.
- Weiterhin keine externen Ressourcen (Chart.js kommt vom Gerät), Seiten werden zeilenweise gestreamt.
- /api/status unverändert (Tab5, Core2 und dc-monitor lesen weiter wie bisher).

## 24-h-Log im RAM optional
- Einstellungen → „24 h data log“ → „Keep a 24 h log in RAM“ (config `log_enabled`, Standard: an).
- Aus: Das Log wird beim Start gar nicht angelegt (~37 KB RAM bleiben frei), der Remote-Abruf
  für das Log entfällt, Dashboard/Einstellungen blenden CSV-Download und Log-Zeilen aus,
  /log.csv antwortet mit „24 h log is switched off“.
- Status wird angezeigt: an / ausgeschaltet / „nicht aktiv – zu wenig RAM beim Start“.

## Statische IP
Geänderte Dateien: `web_settings.html  webserver.py  wifi_manager.py  config.py`

- Einstellungen → „Device & WiFi“ → „IP address“: „Use a static IP address“ mit IP, Subnetzmaske,
  Gateway, DNS (config `static_ip`, Standard: aus = DHCP; DNS leer = Gateway).
- Im Access-Point-Netz des Core2: 192.168.4.x mit Gateway 192.168.4.1 – die Adresse dann im
  Core2 als „Fixed IP“ des Sensor-Slots eintragen.
- Ungültige Angaben werden nicht gespeichert (kein Neustart). Nach dem Speichern lädt die Seite
  unter der neuen Adresse. Der Setup-Access-Point ist nicht betroffen.
- Achtung: eine gültige, aber zum Netz nicht passende Adresse macht die Station im WLAN
  unerreichbar – dann `static_ip.enabled` per USB in /flash/config.json auf false setzen.

## Kopfzeile wie T-Display-S3
Geänderte Datei: `web_head.html` – „C6“-Kürzel links im Kopf, Seitenbreite 1100 px (wie S3 und Core2).

## Sensor-Auswahl (wie in atom-universal, ohne Module)
Geänderte Dateien: `main.py  webserver.py  config.py  web_head.html  web_dash.html  web_settings.html  app.js`,
neu: `sensors.py` (das Kopierskript kopiert sie mit).

- Einstellungen → „Hardware“ → „I2C sensor“: None oder BME688/BME680 (config `sensor`).
  Standard ist **BME688** – bestehende Stationen laufen nach dem Update unverändert weiter.
- „None“: kein I2C-Zugriff, kein Sensor-Task, kein 24-h-Log; Dashboard zeigt einen Hinweis statt
  Kacheln/Diagrammen, die Sensor-Einstellungen sind ausgeblendet (ihre Werte bleiben gespeichert).
  Chart.js wird dann nicht geladen. Die LED bleibt blau, der Taster-Kurzklick tut nichts.
- /api/status unverändert, zusätzlich `"sensor": {"id", "ok", "msg"}` wie bei atom-universal.
  Ohne Sensor bleiben `bme680.ok` und `iaq.ok` auf false.
- Anders als bei atom-universal werden Kacheln und Diagramme hier nicht aus einer
  Sensor-Beschreibung erzeugt: Dashboard, Remote-Vergleich, Differenzdruck und 24-h-Log sind auf
  die BME688-Werte gebaut. Ein weiterer Sensor braucht einen Eintrag in `sensors.py`, seinen Task in
  `main.py` und einen eigenen Block in `web_dash.html`.

## Messnetzwerk Abschnitt 1: Sammel-Puffer, Paket-Abruf mit Quittung, CSV, Logo
Geänderte Dateien: `main.py  webserver.py  web_head.html  web_dash.html  app.js  copy_to_nanoc6_bme688.sh`,
neu: `buffer.py`, `logo.png` (das Kopierskript kopiert beide mit).

### Sammel-Puffer (buffer.py)
- Jede T/H/P-Messung (Takt: Settings → „Temp / humidity / pressure every“, Standard 2 s) landet im
  Arbeitsspeicher, bis zu 1 Stunde (1800 Zeilen ≈ 18 KB). Gas und IAQ hängen an der Zeile, mit der
  sie gemessen wurden (eigener Takt: „Gas / IAQ every“).
- Voll (eine Stunde lang hat niemand abgeholt): die ältesten Zeilen werden überschrieben und in
  `dropped` gezählt.
- Nur RAM: nach Neustart oder Stromausfall ist der Puffer leer.
- Der Puffer wird vor dem 24-h-Log angelegt. Wird der Speicher knapp, das 24-h-Log in den
  Settings ausschalten (spart ca. 37 KB).

### GET /api/buffer – Paket-Abruf für den Sammler (Core2)
| Parameter | Bedeutung |
|---|---|
| `max=<n>` | Zeilen je Paket, Standard 300, höchstens 600 |
| `boot=<id>&ack=<seq>` | gibt alle Zeilen bis `<seq>` frei (Quittung für das zuletzt erhaltene Paket). `<id>` ist das `boot` aus der Antwort; passt es nicht (Gerät hat neu gestartet), wird die Quittung ignoriert (`ack_ignored: true`) |
| `unix=<s>` | Uhrzeit des Sammlers; stellt die Geräte-Uhr, falls sie noch nie gestellt war |

Ablauf für den Sammler:
1. `GET /api/buffer` → Zeilen speichern, `boot` und `last_seq` merken
2. `GET /api/buffer?boot=<boot>&ack=<last_seq>` → quittiert das vorige Paket und liefert das nächste
3. `more: true` → gleich weiter abholen, sonst bis zum nächsten Takt warten
4. Bricht ein Abruf ab: einfach ohne neue Quittung wiederholen, das Paket kommt noch einmal

Antwort:
```json
{"schema": "sensor.buffer/1", "device_name": "Extern 1", "sensor": "bme688",
 "boot": 4931155, "uptime_s": 1399, "unix": 1791045529, "interval_s": 2.0,
 "capacity": 1800, "pending": 703, "dropped": 0, "ack_ignored": false,
 "first_seq": 1, "last_seq": 300, "more": true,
 "fields": ["seq", "t", "temp_c", "humidity", "pressure_hpa", "gas_ohm", "iaq_score"],
 "rows": [[1, 0, 22.00, 45.00, 1009.20, 61000, null], [2, 2, 22.02, 45.10, 1009.20, null, null]]}
```
- `t` = Betriebszeit des Geräts (s) bei der Messung. Zeitpunkt einer Zeile:
  `unix - (uptime_s - t)`. `unix` ist `null`, solange die Uhr nicht gestellt ist.
- `gas_ohm` / `iaq_score` sind nur in den Zeilen gesetzt, bei denen Gas gemessen wurde.
- `seq` zählt ab Start von 1 hoch; nach einem Neustart ändert sich `boot`.

### Ohne Quittung (lesen, ohne etwas freizugeben)
- `GET /api/status` – aktuelle Werte, unverändert; zusätzlich Block `buffer` (Füllstand, `acked`,
  `dropped`, `fetch_age_s`). Für Tab5 und alle Anzeigen.
- `GET /buffer.csv` – alles, was gerade im Puffer liegt, als CSV (Format wie in den Settings).
- Dashboard → „Device“: Füllstand, letzter Abruf, Knopf „Download buffer CSV“.

### Logo
- `logo.png` links im Kopf vor dem „C6“-Kürzel. Die Grafik ist unverändert (transparent, ohne
  Hintergrundfeld), nur von 560×140 auf 368×92 Pixel skaliert und 46 px hoch angezeigt.

### Noch offen / ungetestet
- Lief am PC mit simuliertem Sensor, nicht auf dem NanoC6. Auf dem Gerät prüfen: freier RAM nach dem
  Start (Dashboard → Device) und ob ein Paket mit 300 Zeilen sauber ankommt.
- Das Stellen der Uhr über `unix=` ist auf dem Gerät ungetestet.
