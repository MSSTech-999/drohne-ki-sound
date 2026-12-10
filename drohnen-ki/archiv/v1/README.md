# Drohnen-KI: Personenerkennung mit Rollen

Die Software holt das Livebild der Drohne von der Capture-Karte, erkennt alle Personen und markiert sie mit einem Rahmen:

| Rolle | Farbe | Bedeutung |
|---|---|---|
| ADMIN | grün | bekannte Person aus `personen/admin/` (z. B. ihr selbst) |
| WANTED | rot | gesuchte Person aus `personen/wanted/` |
| CITIZEN | blau | alle anderen |

Wird eine WANTED-Person erkannt, fragt das Programm nach: **B** bestätigt, **V** verwirft. Erst eine bestätigte Person bekommt den dicken roten Rahmen. So entscheidet immer ein Mensch, nicht die KI.

## Installation (einmalig, Windows)
1. Python 3.11 oder 3.12 von python.org installieren (Häkchen "Add Python to PATH").
2. Im Ordner `drohnen-ki` ein Terminal öffnen und eingeben:
   ```
   pip install -r requirements.txt
   ```
3. Beim ersten Start lädt das Programm das Modell `yolo11n.pt` (ca. 5 MB) automatisch herunter. Dafür braucht es einmal Internet, danach läuft alles offline.

## Starten
- Capture-Karte anschliessen, Walksnail-Empfänger per HDMI dran.
- `start.bat` doppelklicken oder im Terminal:
  ```
  python main.py --quelle 1
  ```
- `--quelle 0` ist meist die eingebaute Laptop-Kamera, `1` die Capture-Karte. Kommt ein schwarzes oder falsches Bild: 0, 1, 2 ausprobieren.
- Zum Testen ohne Drohne geht auch eine Videodatei: `python main.py --quelle flug.mp4`
- Demo-Video aufnehmen: `python main.py --quelle 1 --aufnahme demo.mp4`

**Tasten:** B bestätigen, V verwerfen, S Screenshot (Ordner `screenshots/`), Q oder ESC beenden.

## Referenzbilder
- Ganzkörperfotos in `personen/admin/` und `personen/wanted/` legen (.jpg oder .png).
- **Gleiche Kleidung wie beim Test!** Die KI erkennt die Person an der Kleidung, nicht am Gesicht.
- 1 bis 3 Bilder pro Person (vorne, seitlich). Der Dateiname erscheint im Protokoll.
- Nur Testpersonen, die einverstanden sind.

## So funktioniert es (für die VA)
1. **Personen finden:** YOLO11 (ein neuronales Netz, vortrainiert auf dem COCO-Datensatz) sucht im Bild nach der Klasse "person".
2. **Personen verfolgen:** ByteTrack gibt jeder Person eine feste Nummer (#1, #2 ...), auch wenn sie sich bewegt. So muss man eine Person nur einmal bestätigen.
3. **Wiedererkennen über Kleidung:** Jede Person wird in Oberkörper und Unterkörper geteilt. Für beide Teile wird ein **Farbhistogramm im HSV-Farbraum** berechnet (wie oft kommt welche Farbe vor). Das wird mit den Referenzbildern verglichen (Bhattacharyya-Abstand). Ab einer Ähnlichkeit von 55 % gilt die Person als Treffer.
4. **Gegen Flackern:** Über die letzten 15 Bilder wird abgestimmt. Erst wenn 60 % dieselbe Rolle zeigen, wechselt die Farbe.
5. **Mensch entscheidet:** WANTED muss bestätigt werden.
6. **Protokoll:** Jede Erkennung und Bestätigung landet mit Uhrzeit in `protokoll/treffer_....csv`. Es werden keine Bilder gespeichert.

### Warum keine Gesichtserkennung?
- **Physik:** Die Walksnail-Kamera hat ein sehr weites Sichtfeld (160 Grad). Bei 10 m Abstand ist ein Gesicht nur etwa 13 Pixel breit, für Gesichtserkennung bräuchte es etwa 40. Aus der Luft geht das nicht.
- **Recht:** Gesichtsmerkmale sind biometrische Daten und im Schweizer Datenschutzgesetz besonders geschützt (Art. 5 DSG). Kleiderfarben sind viel unproblematischer.
- Rettungsdienste suchen Vermisste ebenfalls nach Kleidung und Wärmebild, nicht nach Gesicht.

### Grenzen (ehrlich in die VA schreiben)
- Zwei Personen mit ähnlicher Kleidung werden verwechselt. Darum die Bestätigung.
- Sehr kleine Personen (unter 40 Pixel hoch) werden nicht verglichen und bleiben CITIZEN.
- Starkes Gegenlicht und Dämmerung verfälschen Farben. Nur bei Tageslicht testen.
- Das OSD des Flight Controllers ist im HDMI-Bild sichtbar. Wenn es stört: in ArduPilot einen leeren OSD-Bildschirm anlegen.

## Einstellungen
Alles in `einstellungen.py`:
- `SCHWELLE` (0.55): höher = strenger, weniger falsche Treffer.
- `MIN_HOEHE_PX` (40): ab welcher Grösse verglichen wird.
- `BILDGROESSE` (640): 960 findet kleinere Personen, ist aber langsamer.
- `FARBEN`: Achtung, OpenCV schreibt Farben als (Blau, Grün, Rot).

**Tipp für die VA:** Testperson in 5, 10, 15, 20, 30 m hinstellen und notieren, ab wann sie erkannt und richtig zugeordnet wird. Das ist eine starke, messbare Auswertung.

## Schneller auf dem ThinkPad (optional, OpenVINO)
Intel-Laptops werden mit OpenVINO deutlich schneller (etwa 2 bis 4 mal):
```
pip install openvino
yolo export model=yolo11n.pt format=openvino
python main.py --quelle 1 --modell yolo11n_openvino_model
```

## Dateien
| Datei | Inhalt |
|---|---|
| `main.py` | Hauptprogramm: Bild holen, erkennen, zeichnen, Tasten |
| `rollen.py` | Kleider-Signatur und Vergleich mit den Referenzbildern |
| `einstellungen.py` | alle Werte und Farben |
| `start.bat` | Doppelklick-Start unter Windows |

## Nächste Schritte nach der VA
Gebiet automatisch abfliegen, Treffer auf der Karte, Folgen mit Mindestabstand: siehe Rechercheplan. Die Steuerung läuft dann über MAVLink (ArduPilot) via ELRS-Backpack des RadioMaster Boxer.
