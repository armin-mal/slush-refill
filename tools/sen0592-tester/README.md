# DFRobot SEN0592 - Sensor-Test & Live-Monitor GUI

Dieses Tool dient zum schnellen Testen und grafischen Live-Monitoring des **DFRobot SEN0592 Ultrasonic Distance Ranging Sensors (RS485 / Modbus-RTU)**.

Es basiert auf den Spezifikationen und Beispielen aus dem DFRobot Wiki:
- [DFRobot SEN0592 Protokoll & Register-Referenz (19640)](https://wiki.dfrobot.com/sen0592/docs/19640)
- [DFRobot SEN0592 Arduino & Hardware Guide (19641)](https://wiki.dfrobot.com/sen0592/docs/19641)

---

## Schnellstart

Einfach die Datei **`start_tester.bat`** doppelklicken.
- Richtet beim ersten Start automatisch die virtuelle Python-Umgebung (`.venv`) ein.
- Installiert die erforderlichen Bibliotheken (`pyserial`, `minimalmodbus`, `matplotlib`).
- Startet direkt die grafische Oberfläche.

---

## Funktionen

1. **Sensor testen (Einzel-Ping):**
   - Schickt eine einzelne Modbus-RTU-Abfrage an den Sensor.
   - Zeigt sofort an, ob der Sensor antwortet, inklusive gemessener Distanz und Temperatur.
   - Liefert bei Timeout oder Übertragungsfehlern klare Diagnose-Hinweise (z.B. A/B-Leitungen tauschen, Baudrate prüfen).

2. **Live-Messung & Diagramm:**
   - Kontinuierliche Live-Aufzeichnung der Distanzwerte.
   - Echtzeit-Diagramm mit mm- und cm-Achsen.
   - Einstellbare Skalierung (Auto-Skalierung, 0–1000 mm oder 0–5000 mm für die vollen 5 Meter).

3. **Temperatur-Messung:**
   - Liest optional auch das Temperatur-Register `0x0102` (in 0.1 °C) aus.

4. **Zwei Betriebsmodi:**
   - **Modbus-RTU (RS485 Direkt):** Wenn der Sensor direkt über einen USB-zu-RS485-Dongle am PC angeschlossen ist (Standard: 115200 Baud, Adresse 1, Register `0x0101`).
   - **Arduino Serial Monitor (ASCII):** Wenn ein Arduino am PC hängt, der den DFRobot-Beispielcode ausführt und Zeilen wie `Distance = 450 mm` sendet.

---

## Sensor-Standardparameter (SEN0592)

| Parameter | Standardwert |
| :--- | :--- |
| **Baudrate** | `115200` bps (8 Datenbits, 1 Stoppbit, keine Parität) |
| **Modbus-Slave-ID** | `1` (0x01) |
| **Register 0x0101 (257 dez)** | Echtzeit-Distanz in mm (15–140 ms Ansprechzeit) |
| **Register 0x0100 (256 dez)** | Verarbeitete/gefilterte Distanz in mm (190–750 ms) |
| **Register 0x0102 (258 dez)** | Temperatur in 0.1 °C |
| **Versorgung** | 7–30 V DC (typ. 12 V oder 24 V) |
| **RS485-Verdrahtung** | A (Data+) an Adapter A, B (Data-) an Adapter B, GND an GND |
