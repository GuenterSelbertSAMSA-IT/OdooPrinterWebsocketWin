"""
OdooPrinter - Windows print client for Odoo (WebSocket backend, OCA report-print-send)

Based on odoo-print-client (https://pypi.org/project/odoo-print-client/).
The CUPS/lp print calls are replaced by Windows printing:
  - PDF: SumatraPDF (bundled in the exe), printed silently
  - ZPL: sent RAW to the printer through the Windows spooler (pywin32)

Runs without a console window, with an icon in the system tray.

Configuration: odoo-printer.ini, searched in this order:
  1. next to OdooPrinter.exe
  2. %ProgramData%\\OdooPrinter\\odoo-printer.ini
  3. %APPDATA%\\OdooPrinter\\odoo-printer.ini
If none exists, a template is created in %APPDATA%\\OdooPrinter and opened.

Log: %LOCALAPPDATA%\\OdooPrinter\\odoo-printer.log
"""
import configparser
import ctypes
import logging
import logging.handlers
import os
import subprocess
import sys
import tempfile
import threading

APP_NAME = "OdooPrinter"
CONFIG_NAME = "odoo-printer.ini"
DEFAULT_CHANNEL = "Standard"
CREATE_NO_WINDOW = 0x08000000

CONFIG_TEMPLATE = """; OdooPrinter - Konfiguration
; Nach dem Bearbeiten OdooPrinter neu starten (Tray-Symbol > Beenden, dann neu starten).

[odoo]
; Basis-URL der Odoo-Instanz, ohne /odoo oder /web am Ende
url = https://meine-firma.odoo.com
; Datenbankname
db = meine-datenbank
; Odoo-Benutzer (am besten ein eigener Benutzer mit minimalen Rechten)
user = drucker
password =
; Bus-Kanal, auf dem dieser Client auf Druckauftraege wartet
channel = Standard
; SSL-Zertifikat pruefen (nur fuer Testsysteme auf false setzen)
ssl_verify = true
; Sekunden ohne Aktivitaet bis zum Keepalive-Ping
ping_interval = 30
"""


def _base_dir():
    """Folder of the exe (frozen) or of this script."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _bundle_dir():
    """Folder with bundled files (PyInstaller extracts them to _MEIPASS)."""
    return getattr(sys, "_MEIPASS", _base_dir())


LOCAL_DIR = os.path.join(os.environ.get("LOCALAPPDATA", _base_dir()), APP_NAME)
LOG_FILE = os.path.join(LOCAL_DIR, "odoo-printer.log")


# --------------------------------------------------------------------------
# Logging
# --------------------------------------------------------------------------
def setup_logging():
    os.makedirs(LOCAL_DIR, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        LOG_FILE, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)-8s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S"
    ))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    if sys.stderr is not None:  # only when started from a console (dev mode)
        root.addHandler(logging.StreamHandler())
    logging.captureWarnings(True)


_logger = logging.getLogger("odoo_printer")


# --------------------------------------------------------------------------
# Single instance (one client per Windows machine, avoids double prints)
# --------------------------------------------------------------------------
_mutex_handle = None


def ensure_single_instance():
    global _mutex_handle
    kernel32 = ctypes.windll.kernel32
    _mutex_handle = kernel32.CreateMutexW(None, False, "Global\\OdooPrinterSingleInstance")
    ERROR_ALREADY_EXISTS = 183
    return kernel32.GetLastError() != ERROR_ALREADY_EXISTS


def message_box(text, title=APP_NAME, error=False):
    flags = 0x10 if error else 0x40  # MB_ICONERROR / MB_ICONINFORMATION
    ctypes.windll.user32.MessageBoxW(None, text, title, flags)


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------
def config_candidates():
    paths = [os.path.join(_base_dir(), CONFIG_NAME)]
    if os.environ.get("ProgramData"):
        paths.append(os.path.join(os.environ["ProgramData"], APP_NAME, CONFIG_NAME))
    if os.environ.get("APPDATA"):
        paths.append(os.path.join(os.environ["APPDATA"], APP_NAME, CONFIG_NAME))
    return paths


def find_config():
    for path in config_candidates():
        if os.path.isfile(path):
            return path
    return None


def create_config_template():
    path = config_candidates()[-1]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(CONFIG_TEMPLATE)
    return path


def load_config(path):
    cp = configparser.ConfigParser(interpolation=None)
    cp.read(path, encoding="utf-8-sig")
    s = cp["odoo"] if cp.has_section("odoo") else {}
    cfg = {
        "url": (s.get("url") or "").strip().rstrip("/"),
        "db": (s.get("db") or "").strip(),
        "user": (s.get("user") or "").strip(),
        "password": s.get("password") or "",
        "channel": (s.get("channel") or DEFAULT_CHANNEL).strip(),
        "ssl_verify": str(s.get("ssl_verify", "true")).strip().lower() not in ("0", "false", "no", "nein"),
        "ping_interval": int(s.get("ping_interval", 30) or 30),
    }
    missing = [k for k in ("url", "db", "user", "password") if not cfg[k]]
    return cfg, missing


# --------------------------------------------------------------------------
# Windows printing (replaces the CUPS functions of odoo_print_client.core)
# --------------------------------------------------------------------------
def find_sumatra():
    candidates = [
        os.path.join(_bundle_dir(), "SumatraPDF.exe"),
        os.path.join(_base_dir(), "SumatraPDF.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\SumatraPDF\SumatraPDF.exe"),
        os.path.expandvars(r"%ProgramFiles%\SumatraPDF\SumatraPDF.exe"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def print_pdf_windows(pdf_bytes, printer_name):
    if not pdf_bytes.startswith(b"%PDF"):
        _logger.error("SECURITY ALERT: The sent file is NOT a real PDF. Aborting.")
        return
    sumatra = find_sumatra()
    if not sumatra:
        _logger.error("SumatraPDF.exe not found - cannot print PDF.")
        return

    target = printer_name or "Standarddrucker"
    _logger.info("Sending PDF to Windows printer: %s", target)
    fd, tmp_path = tempfile.mkstemp(prefix="odoo_", suffix=".pdf")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(pdf_bytes)
        # Keep Sumatra's settings file out of the (temporary) bundle folder
        cmd = [sumatra, "-appdata", LOCAL_DIR]
        cmd += ["-print-to", printer_name] if printer_name else ["-print-to-default"]
        cmd += ["-silent", "-print-settings", "noscale", tmp_path]
        subprocess.run(cmd, check=True, timeout=180, creationflags=CREATE_NO_WINDOW)
        _logger.info("PDF print job handed to Windows spooler")
    except subprocess.CalledProcessError as e:
        _logger.error("SumatraPDF error (printer name correct?): %s", e)
    except subprocess.TimeoutExpired:
        _logger.error("SumatraPDF did not finish within 180 seconds")
    except Exception as e:
        _logger.exception("Unexpected error during PDF printing: %s", e)
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass


def print_raw_windows(raw_bytes, printer_name):
    if not raw_bytes.lstrip().startswith(b"^XA"):
        _logger.error("SECURITY ALERT: The sent file does not look like valid ZPL (missing ^XA). Aborting.")
        return
    import win32print

    target = printer_name or win32print.GetDefaultPrinter()
    _logger.info("Sending ZPL to Windows printer: %s (raw mode)", target)
    try:
        handle = win32print.OpenPrinter(target)
        try:
            win32print.StartDocPrinter(handle, 1, ("Odoo ZPL", None, "RAW"))
            try:
                win32print.StartPagePrinter(handle)
                win32print.WritePrinter(handle, raw_bytes)
                win32print.EndPagePrinter(handle)
            finally:
                win32print.EndDocPrinter(handle)
        finally:
            win32print.ClosePrinter(handle)
        _logger.info("ZPL print job handed to Windows spooler")
    except Exception as e:
        _logger.exception("Error during ZPL printing: %s", e)


# --------------------------------------------------------------------------
# Tray icon and status
# --------------------------------------------------------------------------
STATUS_COLORS = {
    "connecting": (230, 160, 0),
    "connected": (40, 167, 69),
    "error": (200, 40, 40),
}


class StatusTracker(logging.Handler):
    """Derives the connection status from the client's log messages."""

    def __init__(self, on_change):
        super().__init__(level=logging.INFO)
        self.on_change = on_change
        self.status = "connecting"
        self.detail = "Verbinde ..."

    def emit(self, record):
        msg = record.getMessage()
        new, detail = None, None
        if "Connected and listening" in msg:
            new, detail = "connected", "Verbunden"
        elif "Authenticating" in msg or "Reconnecting" in msg:
            new, detail = "connecting", "Verbinde ..."
        elif record.levelno >= logging.ERROR and record.name.startswith("odoo_print_client"):
            if "print" in msg.lower() or "printer" in msg.lower() or "Sumatra" in msg:
                return  # print errors don't change connection state
            new, detail = "error", "Verbindungsfehler"
        if new and (new != self.status or detail != self.detail):
            self.status, self.detail = new, detail
            self.on_change()


def make_icon_image(status):
    from PIL import Image, ImageDraw

    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # printer body
    d.rectangle([18, 6, 46, 22], fill=(255, 255, 255), outline=(60, 60, 60), width=2)    # paper in
    d.rounded_rectangle([6, 20, 58, 46], radius=6, fill=(113, 75, 103))                 # Odoo purple
    d.rectangle([16, 40, 48, 60], fill=(255, 255, 255), outline=(60, 60, 60), width=2)  # paper out
    d.line([22, 48, 42, 48], fill=(120, 120, 120), width=2)
    d.line([22, 54, 38, 54], fill=(120, 120, 120), width=2)
    # status dot
    d.ellipse([42, 2, 62, 22], fill=STATUS_COLORS.get(status, (128, 128, 128)), outline=(255, 255, 255), width=2)
    return img


def open_file(path):
    try:
        os.startfile(path)
    except Exception as e:
        _logger.error("Could not open %s: %s", path, e)


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main():
    setup_logging()

    if not ensure_single_instance():
        message_box("OdooPrinter läuft bereits auf diesem Rechner (siehe Symbol im Infobereich).")
        return

    config_path = find_config()
    if not config_path:
        config_path = create_config_template()
        open_file(config_path)
        message_box(
            "Es wurde noch keine Konfiguration gefunden.\n\n"
            "Eine Vorlage wurde angelegt und geöffnet:\n" + config_path +
            "\n\nBitte URL, Datenbank, Benutzer und Passwort eintragen, speichern "
            "und OdooPrinter erneut starten."
        )
        return

    cfg, missing = load_config(config_path)
    if missing:
        open_file(config_path)
        message_box(
            "In der Konfiguration fehlen Angaben: " + ", ".join(missing) +
            "\n\nDatei: " + config_path + "\n\nBitte ergänzen und OdooPrinter neu starten.",
            error=True,
        )
        return

    if not cfg["ssl_verify"]:
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    # Patch the original client to print via Windows instead of CUPS
    from odoo_print_client import core
    core._print_pdf = print_pdf_windows
    core._print_zpl = print_raw_windows

    if not find_sumatra():
        _logger.warning("SumatraPDF.exe not found - PDF printing will fail.")

    _logger.info("OdooPrinter starting (config: %s, channel: %s)", config_path, cfg["channel"])

    import pystray

    icon = pystray.Icon(APP_NAME)

    def refresh():
        icon.icon = make_icon_image(tracker.status)
        icon.title = f"OdooPrinter – {tracker.detail}\nKanal: {cfg['channel']}"
        try:
            icon.update_menu()
        except Exception:
            pass

    tracker = StatusTracker(refresh)
    logging.getLogger().addHandler(tracker)

    def on_quit(icon_, _item):
        _logger.info("OdooPrinter stopped by user")
        icon_.stop()
        os._exit(0)

    icon.menu = pystray.Menu(
        pystray.MenuItem(lambda _i: f"Status: {tracker.detail}", None, enabled=False),
        pystray.MenuItem(lambda _i: f"Kanal: {cfg['channel']}", None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Protokoll öffnen", lambda *_: open_file(LOG_FILE)),
        pystray.MenuItem("Konfiguration öffnen", lambda *_: open_file(config_path)),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Beenden", on_quit),
    )
    icon.icon = make_icon_image("connecting")
    icon.title = "OdooPrinter – Verbinde ..."

    def run_client():
        try:
            core.run_client(
                cfg["url"], cfg["db"], cfg["user"], cfg["password"], cfg["channel"],
                ssl_verify=cfg["ssl_verify"], ping_interval=cfg["ping_interval"],
            )
        except Exception as e:
            _logger.exception("Client stopped unexpectedly: %s", e)
            tracker.status, tracker.detail = "error", "Client beendet – siehe Protokoll"
            refresh()

    threading.Thread(target=run_client, daemon=True, name="odoo-client").start()
    icon.run()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # last resort: never die silently
        logging.getLogger("odoo_printer").exception("Fatal error")
        message_box(f"OdooPrinter konnte nicht starten:\n\n{exc}\n\nProtokoll: {LOG_FILE}", error=True)
