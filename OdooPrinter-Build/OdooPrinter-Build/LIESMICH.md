# OdooPrinter – Windows-Druckclient für Odoo (WebSocket)

Eine einzelne `OdooPrinter.exe` ohne Installation. Sie verbindet sich per WebSocket mit Odoo und druckt
eingehende Aufträge auf Windows-Drucker. PDF druckt sie über das eingebaute SumatraPDF, ZPL schickt sie
RAW an den Spooler. Die EXE läuft ohne Konsolenfenster mit einem Symbol im Infobereich:
grün = verbunden, orange = verbindet, rot = Fehler.

## 1. Bauen (einmalig, auf einem Windows-PC mit Python 3.10+ und Internet)

1. Ordner entpacken, z. B. nach `C:\OdooPrinter-Build`
2. `build.bat` doppelklicken
3. Ergebnis: `dist\OdooPrinter.exe` (ca. 30 MB, SumatraPDF ist enthalten)

## 2. Konfiguration

`odoo-printer.ini.example` als `odoo-printer.ini` speichern und ausfüllen. Gesucht wird in dieser Reihenfolge:

1. neben `OdooPrinter.exe`
2. `C:\ProgramData\OdooPrinter\odoo-printer.ini` (empfohlen für die AD-Verteilung)
3. `%APPDATA%\OdooPrinter\odoo-printer.ini`

Findet die EXE keine Datei, legt sie eine Vorlage unter 3. an und öffnet sie.

In Odoo muss beim Drucker der **System Name** exakt dem Windows-Druckernamen entsprechen
(PowerShell: `Get-Printer | Select-Object Name`). **Websocket User** muss der Benutzer aus der INI sein.

Protokoll: `%LOCALAPPDATA%\OdooPrinter\odoo-printer.log` (auch über das Tray-Menü erreichbar)

## 3. Verteilung per Active Directory (GPO)

Empfohlen sind GPO-**Einstellungen** (Group Policy Preferences):

1. **Dateien kopieren** (Computerkonfiguration → Einstellungen → Windows-Einstellungen → Dateien)
   - `\\server\netlogon\OdooPrinter\OdooPrinter.exe` → `C:\Program Files\OdooPrinter\OdooPrinter.exe`
   - `\\server\netlogon\OdooPrinter\odoo-printer.ini` → `C:\ProgramData\OdooPrinter\odoo-printer.ini`
2. **Autostart** (Benutzerkonfiguration → Einstellungen → Windows-Einstellungen → Registrierung)
   - Struktur: `HKEY_CURRENT_USER`
   - Schlüssel: `Software\Microsoft\Windows\CurrentVersion\Run`
   - Wertname: `OdooPrinter`, Typ `REG_SZ`
   - Wert: `"C:\Program Files\OdooPrinter\OdooPrinter.exe"`

Alternativ: eine Verknüpfung zur EXE in den Autostart-Ordner legen (`shell:common startup`).

Die INI enthält das Odoo-Passwort im Klartext. Deshalb einen eigenen Odoo-Benutzer mit minimalen Rechten
verwenden und die Leserechte auf `C:\ProgramData\OdooPrinter` einschränken.

## Wichtig

- **Pro Kanal nur ein Client.** Jeder Client, der auf demselben Kanal lauscht, druckt jeden Auftrag.
  Starten mehrere PCs mit Kanal `Standard`, kommt jeder Auftrag mehrfach heraus. Pro Standort bzw.
  Druckergruppe einen eigenen Kanal verwenden. Pro PC startet die EXE nur einmal, auch bei mehreren
  angemeldeten Benutzern.
- Unsignierte PyInstaller-EXEs werden von manchen Virenscannern fälschlich gemeldet. Für Kunden
  die EXE mit einem Code-Signing-Zertifikat signieren oder in der AV-Lösung freigeben.
- SumatraPDF steht unter der GPLv3 (https://github.com/sumatrapdfreader/sumatrapdf). Bei Weitergabe
  diesen Hinweis bzw. Link beilegen.
