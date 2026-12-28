#!/usr/bin/env python3
"""Dateien auf den Core2 (UIFlow2/MicroPython) kopieren -- in EINER seriellen Verbindung.

Warum nicht einfach mpremote?  Beim Oeffnen des USB-Ports startet der ESP32 oft neu
(USB-Serial-JTAG) bzw. die UIFlow2-Startanwendung laeuft noch. mpremote schickt Strg-C
genau einmal, sofort nach dem Oeffnen -- waehrend der Core2 noch bootet -- und haengt
oder gibt mit "could not enter raw repl" auf. Dieses Skript wartet den Start ab, schickt
so lange Strg-C, bis ">>>" kommt, und erledigt dann alles im Raw-REPL ohne neu zu verbinden.

  python3 tools/upload.py --port /dev/ttyACM0 --src STAGE_DIR [--dest /flash]
         [--tls DIR] [--force-tls] [--rm PFAD ...] [--check]

  --src DIR    Inhalt von DIR nach --dest kopieren (Ordner werden angelegt); unveraenderte
               Dateien (SHA-256 gleich) werden uebersprungen.
  --tls DIR    cert.der/key.der nach DEST/tls -- nur wenn dort noch kein cert.der liegt
               (oder --force-tls). Gibt "TLS_UPLOADED" aus, wenn kopiert wurde.
  --rm PFAD    Dateien/leere Ordner auf dem Geraet loeschen (Fehler egal).
  --check      nur verbinden und Geraet/Speicher anzeigen.

Braucht nur pyserial (kommt mit mpremote mit).
"""
import argparse
import base64
import hashlib
import json
import os
import sys
import time

try:
    import serial
except ImportError:
    sys.exit("pyserial fehlt:  pip install --user pyserial   (oder: pip install --user mpremote)")


class DeviceError(Exception):
    pass


class Raw:
    def __init__(self, port, verbose=False):
        self.verbose = verbose
        # exclusive: ein zweites Programm (offenes REPL in einem anderen Fenster) faellt sofort auf
        try:
            self.s = serial.Serial(port, 115200, timeout=0.1, exclusive=True)
        except TypeError:
            self.s = serial.Serial(port, 115200, timeout=0.1)
        except serial.SerialException as e:
            raise DeviceError("Port {} laesst sich nicht oeffnen: {}".format(port, e))

    def close(self):
        try:
            self.s.write(b"\r\x02")          # zurueck in die normale REPL
            self.s.flush()
        except Exception:
            pass
        self.s.close()

    def _read_until(self, end, timeout):
        buf = b""
        t0 = time.time()
        while time.time() - t0 < timeout:
            c = self.s.read(4096)
            if c:
                buf += c
                if end in buf:
                    return buf
        raise DeviceError("Zeitlimit, erwartet {!r}, zuletzt: {!r}".format(end, buf[-200:]))

    def interrupt(self, timeout=40):
        """Start abwarten und laufendes Programm anhalten, bis die REPL '>>>' zeigt."""
        t0 = time.time()
        buf = b""
        lines = 0
        last_send = 0
        while time.time() - t0 < timeout:
            if time.time() - last_send > 0.7:
                self.s.write(b"\r\x03")
                last_send = time.time()
            c = self.s.read(4096)
            if c:
                buf = (buf + c)[-4000:]
                lines += c.count(b"\n")
                if self.verbose:
                    sys.stdout.write(c.decode("utf-8", "replace"))
            if buf.rstrip().endswith(b">>>"):
                # kurz warten: kommt noch Boot-Ausgabe hinterher?
                time.sleep(0.4)
                more = self.s.read(4096)
                if not more or more.rstrip().endswith(b">>>"):
                    return lines
                buf += more
        raise DeviceError("keine REPL ('>>>') nach {} s; letzte Ausgabe:\n{}".format(
            timeout, buf[-600:].decode("utf-8", "replace")))

    def enter_raw(self):
        for _ in range(3):
            self.s.reset_input_buffer()
            self.s.write(b"\r\x01")
            try:
                self._read_until(b"raw REPL; CTRL-B to exit\r\n>", 3)
                return
            except DeviceError:
                self.s.write(b"\r\x03\r\x02")
                time.sleep(0.5)
        raise DeviceError("Raw-REPL laesst sich nicht oeffnen")

    def exec(self, code, timeout=30):
        """Code im Raw-REPL ausfuehren. Antwort: OK <stdout> \x04 <stderr> \x04 >"""
        if isinstance(code, str):
            code = code.encode()
        self.s.reset_input_buffer()
        for i in range(0, len(code), 256):
            self.s.write(code[i:i + 256])
            time.sleep(0.01)          # wie pyboard.py: USB-Puffer des ESP32 nicht ueberfahren
        self.s.write(b"\x04")
        buf = b""
        t0 = time.time()
        while time.time() - t0 < timeout:
            c = self.s.read(4096)
            if c:
                buf += c
                k = buf.find(b"OK")
                if k >= 0:
                    parts = buf[k + 2:].split(b"\x04")
                    if len(parts) >= 3 and parts[2].startswith(b">"):
                        if parts[1].strip():
                            raise DeviceError(parts[1].decode("utf-8", "replace").strip())
                        return parts[0].decode("utf-8", "replace")
                elif len(buf) > 2 and not buf.startswith(b"O"):
                    # Raw-REPL lehnt ab (z.B. Syntax zu lang) -> Meldung zeigen
                    pass
        raise DeviceError("Zeitlimit bei der Ausfuehrung, zuletzt: {!r}".format(buf[-200:]))


def remote_hashes(dev, paths):
    code = """import os, hashlib, binascii
r = {}
for p in %s:
    try:
        h = hashlib.sha256()
        with open(p, 'rb') as f:
            while True:
                b = f.read(1024)
                if not b:
                    break
                h.update(b)
        r[p] = binascii.hexlify(h.digest()).decode()
    except OSError:
        pass
print(r)""" % repr(paths)
    out = dev.exec(code, timeout=120).strip()
    return json.loads(out.replace("'", '"')) if out else {}


def put_file(dev, local, remote):
    with open(local, "rb") as f:
        data = f.read()
    dev.exec("import binascii\nf = open(%r, 'wb')\nw = f.write\na = binascii.a2b_base64" % remote)
    try:
        for i in range(0, len(data), 1536):
            dev.exec("w(a(%r))" % base64.b64encode(data[i:i + 1536]).decode())
    finally:
        dev.exec("f.close()")
    return len(data)


def mkdirs(dev, dirs):
    dev.exec("""import os
for d in %r:
    try:
        os.mkdir(d)
    except OSError:
        pass""" % sorted(dirs))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="/dev/ttyACM0")
    ap.add_argument("--src")
    ap.add_argument("--dest", default="/flash")
    ap.add_argument("--tls")
    ap.add_argument("--force-tls", action="store_true")
    ap.add_argument("--rm", nargs="*", default=[])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()

    dev = Raw(a.port, a.verbose)
    try:
        print("    warte auf das Geraet und halte das laufende Programm an (Strg-C) ...")
        n = dev.interrupt()
        if n:
            print("    ({} Zeilen Startausgabe uebersprungen)".format(n))
        dev.enter_raw()
        info = dev.exec("import os, gc\ngc.collect()\nst = os.statvfs(%r)\n"
                        "print(os.uname().machine, '|', os.uname().release, '|', st[0] * st[3] // 1024, '|', gc.mem_free())"
                        % a.dest).strip()
        machine, rel, free_kb, mem = [x.strip() for x in info.split("|")]
        print("    verbunden: {} (MicroPython {}), {} KB frei auf {}, RAM frei {} KB".format(
            machine, rel, free_kb, a.dest, int(mem) // 1024))
        if a.check:
            return 0

        files = []                                   # (lokal, remote)
        dirs = set()
        if a.src:
            for root, dnames, fnames in os.walk(a.src):
                dnames.sort()
                rel_root = os.path.relpath(root, a.src)
                rdir = a.dest if rel_root == "." else a.dest + "/" + rel_root.replace(os.sep, "/")
                if rel_root != ".":
                    dirs.add(rdir)
                for fn in sorted(fnames):
                    files.append((os.path.join(root, fn), rdir + "/" + fn))
        if a.tls:
            has = dev.exec("import os\ntry:\n    print('cert.der' in os.listdir(%r))\nexcept OSError:\n    print(False)"
                           % (a.dest + "/tls")).strip() == "True"
            if has and not a.force_tls:
                print("    HTTPS-Zertifikat auf dem Geraet vorhanden, bleibt (NEW_CERT=1 fuer ein neues)")
            else:
                dirs.add(a.dest + "/tls")
                for fn in ("cert.der", "key.der"):
                    files.append((os.path.join(a.tls, fn), a.dest + "/tls/" + fn))
                print("TLS_UPLOADED")

        if dirs:
            # Eltern vor Kindern
            mkdirs(dev, sorted(dirs, key=lambda d: d.count("/")))
        if files:
            remote = remote_hashes(dev, [r for _, r in files])
            todo = []
            for l, r in files:
                with open(l, "rb") as f:
                    if remote.get(r) != hashlib.sha256(f.read()).hexdigest():
                        todo.append((l, r))
            print("    {} Dateien, {} unveraendert, {} zu kopieren".format(len(files), len(files) - len(todo), len(todo)))
            total = 0
            t0 = time.time()
            for i, (l, r) in enumerate(todo, 1):
                sys.stdout.write("    [{}/{}] {} ".format(i, len(todo), r))
                sys.stdout.flush()
                n = put_file(dev, l, r)
                total += n
                print("({} KB)".format((n + 1023) // 1024))
            if todo:
                dt = max(time.time() - t0, 0.1)
                print("    {} KB in {:.0f} s".format(total // 1024, dt))
        if a.rm:
            dev.exec("""import os
for p in %r:
    try:
        os.remove(p)
    except OSError:
        try:
            os.rmdir(p)
        except OSError:
            pass""" % a.rm)
        dev.exec("import os\nos.sync() if hasattr(os, 'sync') else None")
        return 0
    except DeviceError as e:
        print("\nFEHLER: {}".format(e), file=sys.stderr)
        return 2
    finally:
        dev.close()


if __name__ == "__main__":
    sys.exit(main())
