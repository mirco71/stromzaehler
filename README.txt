ISKRA MT681 – MQTT Gateway für Raspberry Pi 2

Voraussetzung: Raspberry Pi OS Lite 32 Bit mit Python 3 (empfohlen: unterstützte Debian-basierte Version), Internet für einmalige Paketinstallation, USB-IR-Lesekopf, ioBroker MQTT-Adapter im Server/Broker-Modus, Port 1883 ohne Anmeldung.

1. ZIP auf den Pi kopieren und entpacken (unzip ggf. installieren).
   unzip stromzaehler.zip
   cd stromzaehler
   sudo bash install.sh
2. IP des ioBroker-Servers eingeben. Dienst startet automatisch.
3. Lesekopf auf die optische Datenschnittstelle setzen, USB anschließen.
4. Prüfen: sudo systemctl status stromzaehler
   Live-Protokoll: sudo journalctl -u stromzaehler -f
   Beenden der Anzeige: Strg+C.
5. In ioBroker unter Objekte die MQTT-Adapterinstanz öffnen. Die Topics
   erscheinen nach Empfang, abhängig von den Adaptereinstellungen.

Konfiguration ändern:
 sudo nano /opt/stromzaehler/config.ini
 sudo systemctl restart stromzaehler
USB-Port bei mehreren Geräten explizit setzen:
 ls -l /dev/serial/by-id/ ; ls /dev/ttyUSB* /dev/ttyACM*
 Bevorzugt den vollständigen /dev/serial/by-id/... Pfad eintragen.

Topics unter stromzaehler/: bezug, einspeisung, bezug_tarif1/2 (kWh),
leistung, leistung_bezug, leistung_einspeisung, leistung_l1/l2/l3 (W),
status (online/offline), timestamp (Unix-Sekunden).
Nur tatsächlich empfangene Werte werden gesendet. Retain hält den letzten
Wert auch bei Ausfall; status und timestamp zur Aktualitätsprüfung nutzen.
Sendeintervall ist ein Mindestabstand, keine Garantie neuer Werte pro Sekunde.
Bei fehlenden Leistungsdaten PIN/erweiterte Ausgabe beim Messstellenbetreiber
prüfen. Bei fehlenden Daten Sitz/Ausrichtung des Kopfes und Baudrate prüfen.
MQTT ist unverschlüsselt; nur im vertrauenswürdigen LAN betreiben.
Deinstallation: sudo systemctl disable --now stromzaehler; sudo rm /etc/systemd/system/stromzaehler.service; sudo systemctl daemon-reload
Konfiguration und Programm bleiben unter /opt/stromzaehler erhalten.
