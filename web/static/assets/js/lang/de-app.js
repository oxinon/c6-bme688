/* Deutsche Texte der NanoC6-Station (Schluessel = englischer Text), gemischt in de.js der Vorlage. */
(function (P, A) { for (const k in A) P[k] = Object.assign(P[k] || {}, A[k]); })(window.I18N_PACK = window.I18N_PACK || {comma: true, T: {}, H: {}, S: {}}, {
T: {
"Overview": "Übersicht", "Settings": "Einstellungen", "Live values and history": "Live-Werte und Verlauf",
"Network, sensor, IAQ and log": "Netz, Sensor, IAQ und Log", "Status (JSON)": "Status (JSON)", "Buffer (CSV)": "Puffer (CSV)", "24 h log (CSV)": "24-h-Log (CSV)",
"Menu": "Menü", "Close": "Schließen", "Open menu": "Menü öffnen", "Pages": "Seiten", "To the start page": "Zur Startseite",
"Air quality": "Luftqualität", "Version": "Version", "Firmware": "Firmware", "Device": "Gerät", "Address": "Adresse", "Free RAM": "Freier RAM", "Sensor": "Sensor",
"Local · live": "Lokal · live", "Local": "Lokal", "Remote": "Remote", "Temperature": "Temperatur", "Humidity": "Luftfeuchte", "Pressure": "Luftdruck",
"Gas resistance": "Gaswiderstand", "Air quality (IAQ)": "Luftqualität (IAQ)", "History": "Verlauf", "Period": "Zeitraum",
"Last 5 minutes": "Letzte 5 Minuten", "Last 10 minutes": "Letzte 10 Minuten", "Last 30 minutes": "Letzte 30 Minuten", "Last 1 hour": "Letzte Stunde",
"Last 3 hours": "Letzte 3 Stunden", "Last 6 hours": "Letzte 6 Stunden", "Last 12 hours": "Letzte 12 Stunden", "Last 24 hours": "Letzte 24 Stunden",
"With the 24 h log switched on, the station supplies the last 24 h when the page opens. Without it, values are only collected while this page stays open. Solid = local, dashed = remote.":
  "Bei eingeschaltetem 24-h-Log liefert die Station beim Öffnen die letzten 24 h. Ohne Log werden Werte nur gesammelt, solange diese Seite offen ist. Durchgezogen = lokal, gestrichelt = Remote.",
"Temperature (°C)": "Temperatur (°C)", "Humidity (%)": "Luftfeuchte (%)", "Pressure (hPa)": "Luftdruck (hPa)", "Air quality (IAQ, 0–100)": "Luftqualität (IAQ, 0–100)",
"Gas resistance (kΩ)": "Gaswiderstand (kΩ)", "Differential pressure local − remote (Pa)": "Differenzdruck lokal − Remote (Pa)",
"Positive = local pressure higher than remote. 1 hPa = 100 Pa, roughly 12 Pa per metre of height. A constant offset between two sensors is normal; zero it in the settings.":
  "Positiv = lokaler Druck höher als Remote. 1 hPa = 100 Pa, etwa 12 Pa je Meter Höhe. Ein fester Versatz zwischen zwei Sensoren ist normal und lässt sich in den Einstellungen ausgleichen.",
"waiting for data…": "warte auf Daten…",
"IAQ calibration": "IAQ-Kalibrierung", "Baseline confidence": "Sicherheit der Referenz", "Baseline mode": "Referenz-Modus", "Fixed": "Fest", "Rolling": "Gleitend",
"Recalibrate now": "Jetzt neu kalibrieren", "Recalibration started, the confidence counts up again.": "Neu-Kalibrierung gestartet, die Sicherheit zählt wieder hoch.",
"Station not reachable.": "Station nicht erreichbar.", "Not reachable": "Nicht erreichbar",
"Resets the baseline immediately, best right after airing out. A short click on the button on the device does the same; holding it for 5 s restarts the station.":
  "Setzt die Referenz sofort zurück, am besten direkt nach dem Lüften. Ein kurzer Druck auf die Taste am Gerät tut dasselbe; 5 s halten startet die Station neu.",
"Data and memory": "Daten und Speicher", "Collector buffer": "Sammel-Puffer", "Last fetch by the collector": "Letzter Abruf durch den Sammler", "24 h log": "24-h-Log",
"Buffer as CSV": "Puffer als CSV", "24 h log as CSV": "24-h-Log als CSV", "switched off": "ausgeschaltet", "not active - too little free RAM at boot": "nicht aktiv, zu wenig RAM beim Start",
"The buffer keeps every reading of up to 1 h until the collector (Core2) has fetched and acknowledged it. Buffer and log are in RAM and are cleared by a restart.":
  "Der Puffer hält jede Messung bis zu 1 h, bis der Sammler (Core2) sie abgeholt und quittiert hat. Puffer und Log liegen im RAM und sind nach einem Neustart leer.",
"{a} of {b} rows, {c} of {d} min": "{a} von {b} Zeilen, {c} von {d} min", "{n} lost": "{n} verloren", "never": "nie", "{n} s ago": "vor {n} s", "{n} min ago": "vor {n} min",
"{a} of {b} rows, every {c} s": "{a} von {b} Zeilen, alle {c} s",
"Calibrating": "Kalibriert…", "Calibrated": "Kalibriert", "Calibration {n} %": "Kalibrierung {n} %", "Air": "Luft",
"Excellent": "Ausgezeichnet", "Good": "Gut", "Moderate": "Mäßig", "Poor": "Schlecht", "Very poor": "Sehr schlecht",
"WiFi connected": "WLAN verbunden", "Access point": "Access Point", "Reconnecting": "Verbindet neu", "No sensor": "Kein Sensor", "Sensor OK": "Sensor OK", "Sensor error": "Sensorfehler",
"Device name": "Gerätename", "I2C sensor (Grove port)": "I2C-Sensor (Grove-Anschluss)",
"A changed sensor takes effect after the restart; the matching parts of the pages then appear automatically.": "Ein anderer Sensor gilt nach dem Neustart; die passenden Teile der Seiten erscheinen dann von selbst.",
"WiFi": "WLAN", "Network name (SSID)": "Netzwerkname (SSID)", "Password (empty = unchanged)": "Passwort (leer = unverändert)",
"stored": "gespeichert", "none stored": "keins gespeichert", "Open network (delete the stored password)": "Offenes Netz (gespeichertes Passwort löschen)",
"Leave the SSID empty to start in setup mode (own access point) on the next boot.": "SSID leer lassen, um beim nächsten Start den Einrichtungsmodus (eigener Access Point) zu öffnen.",
"IP address": "IP-Adresse", "Currently": "Aktuell", "Use a static IP address (instead of DHCP)": "Feste IP-Adresse verwenden (statt DHCP)",
"Subnet mask": "Subnetzmaske", "Gateway (router)": "Gateway (Router)", "DNS server": "DNS-Server", "empty = gateway": "leer = Gateway",
"Pick an address outside the router's DHCP range (or reserve it there). In the Core2 access point network use 192.168.4.x with gateway 192.168.4.1. With wrong values the station is no longer reachable in your WiFi. The setup access point is not affected.":
  "Eine Adresse außerhalb des DHCP-Bereichs des Routers wählen (oder dort reservieren). Im Access-Point-Netz des Core2: 192.168.4.x mit Gateway 192.168.4.1. Mit falschen Werten ist die Station im WLAN nicht mehr erreichbar. Der Einrichtungs-Access-Point ist nicht betroffen.",
"BME688 sensor": "BME688-Sensor", "I2C address": "I2C-Adresse", "Temperature, humidity, pressure every (s)": "Temperatur, Feuchte, Druck alle (s)", "Gas / IAQ every (s)": "Gas / IAQ alle (s)",
"Temperature, humidity and pressure are measured with the gas heater off, so 2 s is fine (min. 1 s). Only the gas reading fires the heater (about 300 °C); keep it at 60 s or more.":
  "Temperatur, Feuchte und Druck werden bei ausgeschalteter Gasheizung gemessen, daher sind 2 s in Ordnung (min. 1 s). Nur die Gasmessung heizt (etwa 300 °C); dort 60 s oder mehr lassen.",
"Calibration offsets": "Korrekturwerte", "Fixed (calibrate once at boot)": "Fest (einmal beim Start kalibrieren)", "Rolling (keeps adapting)": "Gleitend (passt sich laufend an)",
"Burn-in readings": "Einlauf-Messungen", "Burn-in factor": "Einlauf-Faktor", "Tau up (h)": "Tau aufwärts (h)", "Tau down (h)": "Tau abwärts (h)",
"Ideal humidity (%)": "Ideale Feuchte (%)", "Humidity weight (0–1)": "Gewicht der Feuchte (0–1)", "Calibration time until the first score": "Kalibrierdauer bis zum ersten Wert",
"Calibration takes burn-in readings × factor gas readings. The humidity weight is the share of the score driven by humidity; the rest comes from the gas resistance.":
  "Die Kalibrierung dauert Einlauf-Messungen × Faktor Gasmessungen. Das Gewicht der Feuchte ist ihr Anteil am Wert; der Rest kommt vom Gaswiderstand.",
"Remote station": "Remote-Station", "IP of the second station (empty = off)": "IP der zweiten Station (leer = aus)", "Differential pressure offset (Pa)": "Korrektur Differenzdruck (Pa)",
"A second, identical station shown as “Remote” in the overview. Your browser fetches it directly, so it must be able to reach both stations. The offset only shifts the differential pressure (steady −75 Pa at the same height: enter 75).":
  "Eine zweite, baugleiche Station, in der Übersicht als „Remote“ gezeigt. Der Browser fragt sie direkt ab und muss daher beide Stationen erreichen. Die Korrektur verschiebt nur den Differenzdruck (konstant −75 Pa auf gleicher Höhe: 75 eintragen).",
"Keep a 24 h log in RAM (CSV download)": "24-h-Log im RAM führen (CSV-Download)", "Log interval (s)": "Log-Intervall (s)", "CSV format": "CSV-Format", "CSV time": "CSV-Zeit",
"Excel German ( ; and 1,23 )": "Excel deutsch ( ; und 1,23 )", "Standard ( , and 1.23 )": "Standard ( , und 1.23 )", "Berlin (CET/CEST)": "Berlin (MEZ/MESZ)", "UTC": "UTC",
"One averaged row per interval: 60 s need 37 KB of RAM, 30 s need 75 KB. If RAM is too tight at boot, a longer interval is used automatically.":
  "Eine gemittelte Zeile je Intervall: 60 s brauchen 37 KB RAM, 30 s 75 KB. Reicht der RAM beim Start nicht, gilt automatisch ein längeres Intervall.",
"Save & restart": "Speichern und neu starten", "Saving, the station restarts.": "Speichert, die Station startet neu."
},
H: {
"No I2C sensor selected. If one is connected to the Grove port, choose it under <a href=\"/settings\">Settings</a>.": "Kein I2C-Sensor gewählt. Ist einer am Grove-Anschluss angeschlossen, unter <a href=\"/settings\">Einstellungen</a> auswählen."
}
});
