#!/bin/bash
# Kopiert das Projekt auf einen M5Stack NanoC6 (UIFlow2), der als BME688-Station laeuft.
# Fuer alle Stationen gleich; /flash/config.json (WLAN, Name, Remote-IP) wird NICHT angefasst.
#
#   bash copy_to_nanoc6_bme688.sh [PORT]     Vorgabe /dev/ttyACM0. Haengen mehrere Geraete am USB,
#                                            den Namen aus /dev/serial/by-id/ angeben.
#   STAGE=ordner bash copy_to_nanoc6_bme688.sh   nur zusammenstellen, nichts kopieren (fuer pc/run_pc.py)
#
# Module gehen als .mpy aufs Geraet (weniger RAM beim Start), CSS/JS gebuendelt und gzip-komprimiert.
# Unveraenderte Dateien ueberspringt tools/upload.py.
set -e
cd "$(dirname "$0")"
PORT="${1:-/dev/ttyACM0}"
MODULES="config led wifi_manager sensors bme680 iaq datalog buffer webserver neopixel"
# Dateien aelterer Versionen, die auf dem Geraet nicht mehr gebraucht werden
OLD="web_head.html web_dash.html web_settings.html web_tail.html app.js chart.min.js.gz logo.png logo-dark.png logo-light.png"

command -v mpy-cross >/dev/null || { echo "FEHLER: mpy-cross fehlt (pip install --user mpy-cross)"; exit 1; }
if [ -n "$STAGE" ]; then F="$STAGE"; ONLY=1; else F=$(mktemp -d); trap 'rm -rf "$F"' EXIT; fi
S=web/static/assets; D="$F/web"
mkdir -p "$D"
RM=""
for m in $MODULES; do mpy-cross "$m.py" -o "$F/$m.mpy"; RM="$RM /flash/$m.py"; done   # .py wuerde die .mpy verdecken
for f in $OLD; do RM="$RM /flash/$f"; done
# Frisch geflashtes UIFlow2 bringt eine boot.py mit, die im Startmenue bleibt statt main.py zu starten
RM="$RM /flash/boot.py /flash/web/i18n.js.gz"
cp main.py "$F/"
cp web/*.html "$F/web/"
# Alles liegt flach in /flash/web: jeder Ordner kostet im Dateisystem 8 KB, und es hat nur 516 KB.
# Der Webserver nimmt von /static/... nur den Dateinamen. Schriften, die das Design nicht nutzt, bleiben hier.
for f in inter-v13-latin-400 inter-v13-latin-500 inter-v13-latin-600 montserrat-v26-latin-700; do cp $S/fonts/$f.woff2 "$D/"; done
cat $S/fonts/LICENSE-*.txt | gzip -9n > "$D/font-licenses.txt.gz"
cp $S/img/logo.png "$D/"
cat $S/css/layout.css $S/css/components.css $S/css/app.css $S/css/v2.css web/static/hub.css \
  | sed -E '/^@font-face.*(latin-300|v26-latin-600)/d' | gzip -9n > "$D/all.css.gz"
cat $S/js/i18n.js $S/js/ui-common.js | gzip -9n > "$D/all.js.gz"
cat $S/js/shell.js $S/js/app.js | gzip -9n > "$D/app.js.gz"
gzip -9nc $S/js/lang/de.js > "$D/de.js.gz"
gzip -9nc $S/js/lang/de-app.js > "$D/de-app.js.gz"
( cd "$F/web" && find . -type f ! -name version.txt | sort | xargs cat | sha256sum | cut -c1-8 ) > "$F/web/version.txt"
echo ">>> $(find "$F" -type f | wc -l) Dateien, $(du -sk --apparent-size "$F" | cut -f1) KB"
[ -n "$ONLY" ] && exit 0

if command -v fuser >/dev/null && fuser "$PORT" >/dev/null 2>&1; then echo "FEHLER: $PORT ist von einem anderen Programm belegt"; exit 1; fi
python3 tools/upload.py --port "$PORT" --src "$F" --dest /flash --rm $RM
echo ">>> Fertig. Neustart mit: mpremote connect $PORT reset"
