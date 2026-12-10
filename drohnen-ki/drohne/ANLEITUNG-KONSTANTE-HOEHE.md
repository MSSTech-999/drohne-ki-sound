# Anleitung: Drohne hält Höhe und Position (ArduPilot Loiter)

Ziel: Die Drohne steht in der Luft still, auf **konstanter Höhe** und auf **demselben Punkt**, wenn man die Knüppel loslässt.
Das kann ArduPilot schon von selbst, mit dem Flugmodus **Loiter**. Es braucht dafür **keine eigene Programmierung**.

| Modus | hält Höhe | hält Position | braucht GPS |
|---|---|---|---|
| Stabilize | nein (Pilot gibt Gas) | nein | nein |
| AltHold | ja (Barometer) | nein, treibt seitlich ab | nein |
| **Loiter** | **ja** | **ja** | **ja** |

**Wichtig:** Loiter geht nur **draussen**. Drinnen gibt es kein GPS-Signal, dort hält die Drohne höchstens die Höhe (AltHold) und treibt weg. Eine 7-Zoll-Drohne mit 6S gehört nicht in einen Raum.

Alle Werte hier gelten für ArduCopter 4.x. In Mission Planner steht bei jedem Parameter eine Erklärung: im Zweifel dort nachlesen. Hinweis: Die Parameter-Werte sind nach bestem Wissen zusammengestellt, aber nicht an eurer Drohne getestet. Mit der Fachperson zusammen prüfen.

---

## Schritt 0: Voraussetzungen
- [ ] ESC-Lötfehler behoben (Kondensator-Beinchen, kalte Lötstelle am Plus-Pad)
- [ ] Vor dem ersten Strom: Polarität geprüft, mit Multimeter kein Kurzschluss zwischen + und − am XT60, erstes Einstecken mit Smoke Stopper
- [ ] Motoren angelötet
- [ ] **Propeller sind während der ganzen Einrichtung NICHT montiert**
- [ ] Fernpiloten-Zertifikat A1/A3 (BAZL, online, CHF 20), Drohne registriert, Betreibernummer an der Drohne, Haftpflicht geklärt
- [ ] Fachperson ist bei allen Flügen dabei

---

## Schritt 1: Anschlüsse richtig einstellen (UART)
**Die Bau-Doku stimmt hier nicht.** Auf dem Matek H743 heissen die Anschlüsse in ArduPilot anders als auf der Platine:

| Lötpads auf der Platine | in ArduPilot | angeschlossen | Einstellung |
|---|---|---|---|
| TX7/RX7 (UART7) | SERIAL1 | GPS | `SERIAL1_PROTOCOL = 5` (GPS) |
| TX1/RX1 (USART1) | SERIAL2 | Empfänger RP3 (ELRS) | `SERIAL2_PROTOCOL = 23` (RCIN) |
| TX3/RX3 (USART3) | SERIAL4 | Walksnail VTX | `SERIAL4_PROTOCOL = 42` (DisplayPort), `OSD_TYPE = 5` |

- In der Bau-Doku steht `SERIAL1_PROTOCOL = 23`. Das wäre falsch, weil SERIAL1 das GPS ist.
- Quelle: ArduPilot-Doku "Matek H743" (Abschnitt UART Mapping). Bitte dort kontrollieren.
- Nach dem Ändern: Flight Controller neu starten. Danach müssen in Mission Planner GPS-Satelliten erscheinen (draussen) und die Knüppelbewegungen bei "Radio Calibration" sichtbar sein.

---

## Schritt 2: Grundeinstellungen in Mission Planner
Drohne per USB am PC, Mission Planner verbinden.

**Rahmen**
- [ ] `FRAME_CLASS = 1` (Quad), `FRAME_TYPE = 1` (X)

**Kalibrieren** (Setup > Mandatory Hardware)
- [ ] **Accel Calibration:** Drohne nacheinander flach, links, rechts, Nase runter, Nase hoch, auf dem Rücken hinlegen
- [ ] **Compass:** draussen, weg von Metall und Auto. Drohne in alle Richtungen drehen, bis die Balken voll sind. **Für Loiter der wichtigste Schritt:** Ein schlecht kalibrierter Kompass lässt die Drohne in Kreisen fliegen statt still zu stehen ("Toilet Bowling").
- [ ] **Radio Calibration:** alle Knüppel und Schalter bis an den Anschlag bewegen

**Motoren und ESC**
- [ ] `MOT_PWM_TYPE = 6` (DShot600, passt zum Tekko32)
- [ ] **Motor Test** (Setup > Optional Hardware > Motor Test), **ohne Propeller**: Motor A ist vorne rechts, dann im Uhrzeigersinn B, C, D. Reihenfolge prüfen.
- [ ] Drehrichtung (von oben gesehen): vorne rechts und hinten links **gegen** den Uhrzeigersinn, vorne links und hinten rechts **im** Uhrzeigersinn. Falsch? Im ESC-Programm umdrehen oder zwei Motorkabel tauschen.

**Startwerte für 7 Zoll**
- [ ] Setup > Mandatory Hardware > **Initial Tune Parameters**: Propellergrösse 7 Zoll, Akku 6S (LiPo) eintragen, übernehmen. Das setzt passende Filter und Regelwerte.

**Akku überwachen**
- [ ] `BATT_MONITOR = 4` (Spannung und Strom), Spannung mit Multimeter vergleichen und Faktor anpassen
- [ ] `BATT_LOW_VOLT = 21.0` (3,5 V pro Zelle), `BATT_CRT_VOLT = 19.8` (3,3 V pro Zelle)

---

## Schritt 3: Schalter am RadioMaster Boxer belegen
| Schalter | Funktion | Einstellung |
|---|---|---|
| 3-Stufen-Schalter | Flugmodus | `FLTMODE_CH` = Kanal des Schalters. Stufe 1: Stabilize (0), Stufe 2: AltHold (2), Stufe 3: **Loiter (5)** |
| 2-Stufen-Schalter | Scharfschalten (Arm/Disarm) | `RCx_OPTION` = Arm/Disarm (im Dropdown auswählen) |
| 2-Stufen-Schalter | **Notaus** (Motoren sofort aus) | `RCx_OPTION = 31` (Motor Emergency Stop) |
| 2-Stufen-Schalter (später) | AutoTune | `RCx_OPTION = 17` |

- `x` ist die Kanalnummer des Schalters (bei Radio Calibration ablesen).
- **Unterschied kennen:** Moduswechsel = Pilot übernimmt, Drohne bleibt in der Luft. Notaus = Motoren aus, Drohne fällt. Notaus nur im Notfall.

---

## Schritt 4: Sicherheit (Failsafe und Geofence)
- [ ] **Funkverlust:** `FS_THR_ENABLE = 1` (Rückkehr zum Start, RTL)
- [ ] **Akku leer:** `BATT_FS_LOW_ACT = 2` (RTL), `BATT_FS_CRT_ACT = 1` (Landen)
- [ ] **Rückkehrhöhe:** `RTL_ALT = 1500` (Zentimeter, also 15 m)
- [ ] **Geofence** (unsichtbarer Zaun): `FENCE_ENABLE = 1`, `FENCE_TYPE = 3` (Höhe und Kreis), `FENCE_ALT_MAX = 40` (m), `FENCE_RADIUS = 100` (m), `FENCE_ACTION = 1` (RTL)
- [ ] Failsafe testen, **ohne Propeller**: Drohne scharf schalten, Funke ausschalten, in Mission Planner muss "Failsafe" erscheinen

---

## Schritt 5: Fliegen in Stufen
**Ort:** draussen, freies Feld, mind. 150 m weg von Häusern, Strassen und Erholungsgebieten, keine Unbeteiligten. Drohnenkarte prüfen: map.geo.admin.ch. Fachperson am Controller, Sichtverbindung. Wenig Wind.

Jede Stufe erst, wenn die vorherige sauber klappt:

1. **Stabilize:** auf ca. 1 m schweben, 30 Sekunden. Liegt sie ruhig? Kein Zittern, kein Schwingen? Landen.
2. **AltHold:** auf 2 bis 3 m steigen, Gasknüppel in die Mitte. Die Höhe muss stehen bleiben (seitlich korrigiert der Pilot).
3. **Vibrationen prüfen:** Nach dem Flug in Mission Planner das Log öffnen ("VIBE"). Werte unter 30 sind gut, über 60 schlecht (Motoren, Propeller oder Befestigung prüfen).
4. **AutoTune:** In AltHold auf ca. 10 m, AutoTune-Schalter ein. Die Drohne wackelt nun mehrere Minuten selbständig hin und her und lernt die besten Regelwerte. Danach landen und **mit eingeschaltetem AutoTune-Schalter** disarmen, dann werden die Werte gespeichert. Nur bei wenig Wind.
5. **Loiter:** Vor dem Umschalten in Mission Planner prüfen:
   - GPS: 3D Fix, **mind. 10 Satelliten**, HDOP unter 1,5
   - EKF-Anzeige grün
   - Dann in AltHold steigen, auf Loiter umschalten, **Knüppel loslassen**. Die Drohne hält Höhe und Position.
6. **Abbruch jederzeit:** auf AltHold oder Stabilize schalten und von Hand landen.

**Typische Probleme in Loiter**
| Problem | Ursache | Lösung |
|---|---|---|
| fliegt Kreise, die grösser werden | Kompass gestört oder schlecht kalibriert | Kompass neu kalibrieren, GPS/Kompass weiter weg von Stromkabeln montieren |
| treibt langsam weg | wenig Satelliten, GPS ungenau | länger warten bis mehr Satelliten, freie Sicht zum Himmel |
| "Bad EKF" / lässt sich nicht scharf schalten | Sensoren uneinig | Kompass und Accel neu kalibrieren, Drohne neu starten |
| Höhe schwankt | Vibrationen, Wind auf das Barometer | Vibrationen senken, Barometer mit Schaumstoff abdecken |

---

## Danach: die KI ins Spiel bringen
Wenn Loiter sauber funktioniert, kann der Laptop die Drohne über MAVLink steuern (Modus **Guided**): "steig auf 5 m und halte diesen Punkt" oder "flieg zu Punkt X". ArduPilot fliegt, die KI gibt nur das Ziel vor. Die Verbindung läuft über das ELRS-Backpack des Boxer (WLAN). Details stehen in der Recherche.

---

## Checkliste vor jedem Flug
- [ ] Akku voll, nicht aufgebläht, fest montiert
- [ ] Propeller fest und richtig herum
- [ ] Mission Planner: GPS-Satelliten, EKF grün, keine Warnungen
- [ ] Flugmodus-Schalter auf Stabilize, Notaus getestet
- [ ] Gelände frei, keine Unbeteiligten, Beobachter da
- [ ] Nach dem Flug: Akku auf Lagerspannung (3,8 V pro Zelle), nie unbeaufsichtigt laden
