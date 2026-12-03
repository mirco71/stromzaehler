ISKRA MT681 – MQTT Gateway für Raspberry Pi (ein oder zwei Lesköpfe)

Voraussetzung: Raspberry Pi OS Lite 32 Bit (für Pi 1: Legacy-Version, siehe Hinweis unten),
Internet für einmalige Paketinstallation, je Zähler ein USB-IR-Lesekopf, MQTT-Broker
(z. B. ioBroker MQTT-Adapter im Server/Broker-Modus), Port 1883 ohne Anmeldung.

1. ZIP auf den Pi kopieren und entpacken (unzip ggf. installieren).
   unzip stromzaehler.zip
   cd stromzaehler
   sudo bash install.sh
2. IP des MQTT-Brokers eingeben. Dienst startet automatisch.
3. Lesekopf(e) auf die optische Datenschnittstelle setzen, USB anschließen.
4. Prüfen: sudo systemctl status stromzaehler
   Live-Protokoll: sudo journalctl -u stromzaehler -f
   Beenden der Anzeige: Strg+C.
5. In ioBroker unter Objekte die MQTT-Adapterinstanz öffnen. Die Topics
   erscheinen nach Empfang, abhängig von den Adaptereinstellungen.

Konfiguration ändern:
 sudo nano /opt/stromzaehler/config.ini
 sudo systemctl restart stromzaehler

Mehrere Lesköpfe:
 Je Zähler ein Abschnitt [zaehler1], [zaehler2] usw. in config.ini mit eigenem
 serial_port und topic. Abschnitte mit enabled = false werden ignoriert.
 Ports eindeutig angeben: ls -l /dev/serial/by-id/
 Bevorzugt den vollständigen /dev/serial/by-id/... Pfad eintragen, denn /dev/ttyUSB0
 kann nach einem Neustart die Zuordnung wechseln.

Topics je Zähler (Beispiel topic = stromzaehler/zaehler1):
 stromzaehler/zaehler1/bezug, einspeisung, bezug_tarif1/2 (kWh)
 stromzaehler/zaehler1/leistung, leistung_bezug, leistung_einspeisung,
 leistung_l1/l2/l3 (W)
 stromzaehler/zaehler1/status (online/offline), timestamp (Unix-Sekunden)
 stromzaehler/status (Gesamtstatus des Gateways; bei Absturz über Will auf offline)

Nur tatsächlich empfangene Werte werden gesendet. Retain hält den letzten
Wert auch bei Ausfall; status und timestamp zur Aktualitätsprüfung nutzen.
Bei Absturz des Pi bleibt der Zähler-Status bis zum Neustart stehen. Die Aktualität
also über timestamp prüfen.
Sendeintervall ist ein Mindestabstand, keine Garantie neuer Werte pro Sekunde.
Bei fehlenden Leistungsdaten PIN/erweiterte Ausgabe beim Messstellenbetreiber
prüfen. Bei fehlenden Daten Sitz/Ausrichtung des Kopfes und Baudrate prüfen.
MQTT ist unverschlüsselt; nur im vertrauenswürdigen LAN betreiben.

Hinweis Pi 1 Model B (ARMv6, 256 MB): Legacy-Image verwenden (siehe Raspberry Pi Imager).

Deinstallation: sudo systemctl disable --now stromzaehler; sudo rm /etc/systemd/system/stromzaehler.service; sudo systemctl daemon-reload
Konfiguration und Programm bleiben unter /opt/stromzaehler erhalten.
