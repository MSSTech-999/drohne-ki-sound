# Drohnen-KI: Laptop-Test

Diese Version ist zum Ausprobieren mit der **eingebauten Laptop-Kamera**. Die Erkennung ist genau gleich wie in der Drohnen-Version (Ordner `drohne`). Zusätzlich kann man sich direkt über die Kamera einlernen.

## Schnellstart Laptop
1. Einmalig `installieren.bat` doppelklicken (braucht Internet).
2. `start.bat` doppelklicken. Es öffnet sich ein Fenster mit dem Kamerabild.
3. Allein vor die Kamera stehen und **A** drücken: du bist jetzt ADMIN (grün).
4. Eine zweite Person allein vor die Kamera, **W** drücken: sie ist jetzt WANTED (rot).
5. Beide zusammen vor die Kamera: grün und rot. Eine dritte, unbekannte Person wird blau (CITIZEN).
6. Bei WANTED mit **B** bestätigen oder mit **V** verwerfen.

Die Tasten A und W gibt es in beiden Versionen.

Wichtig beim Einlernen: Nur **eine** Person im Bild, Gesicht gut sichtbar. Die Fotos landen in `personen/admin` bzw. `personen/wanted`. Falsche Fotos dort einfach löschen.

Kommt das falsche Bild (z. B. eine zweite Kamera): in `start.bat` die `0` durch `1` ersetzen.

## Kamera schwarz?
1. **Kamera-Sperre am Laptop:** Viele HP-Laptops haben eine Taste mit Kamera-Symbol (oft F10 oder bei den Funktionstasten) oder einen Schieber, der die Kamera abschaltet. Leuchtet ein Lämpchen auf der Taste, ist die Kamera aus.
2. **Windows-Datenschutz:** Einstellungen, Datenschutz und Sicherheit, Kamera. "Kamerazugriff" und "Desktop-Apps den Zugriff auf die Kamera erlauben" müssen an sein.
3. **Kamera besetzt:** Teams, Zoom oder die Kamera-App schliessen.
4. **Falsche Kamera oder Schnittstelle:** `kamera-test.bat` doppelklicken. Es probiert alle Kameras und sagt, welche Einstellung in `start.bat` gehört, z. B. `python main.py --quelle 0 --schnittstelle msmf`. Manche Laptops haben zusätzlich eine Infrarot-Kamera (für Windows Hello), die fast schwarze Bilder liefert.

---

# Drohnen-KI: Personenerkennung mit Rollen

Die Software holt das Livebild der Drohne von der Capture-Karte, erkennt alle Personen und markiert sie mit einem Rahmen:

| Rolle | Farbe | Bedeutung |
|---|---|---|
| ADMIN | grün | bekannte Person aus `personen/admin/` (z. B. ihr selbst) |
| WANTED | rot | gesuchte Person aus `personen/wanted/` |
| CITIZEN | blau | alle anderen |

**Version 3: Es entscheidet immer das Gesicht.** Personen ohne sichtbares Gesicht bleiben CITIZEN mit dem Hinweis "(kein Gesicht)". Für Flüge draussen aus grosser Höhe kann man in `einstellungen.py` mit `NUR_GESICHT = False` die Kleidung als Ersatz einschalten.

Wird eine WANTED-Person erkannt, fragt das Programm nach: **B** bestätigt, **V** verwirft. Erst eine bestätigte Person bekommt den dicken roten Rahmen. So entscheidet immer ein Mensch, nicht die KI.

## Installation (einmalig, Windows)
1. Python 3.11 oder 3.12 von python.org installieren (Häkchen "Add Python to PATH").
2. Im Ordner `drohnen-ki` ein Terminal öffnen und eingeben:
   ```
   pip install -r requirements.txt
   ```
3. Beim ersten Start lädt das Programm das Modell `yolo11n.pt` (ca. 5 MB) automatisch herunter. Dafür braucht es einmal Internet, danach läuft alles offline.

## Demo für die Präsentation (im Zimmer)
Empfehlung: **Propeller ab**, Akku dran (damit VTX und Kamera laufen), Drohne in der Hand oder auf einem Stativ/Regal auf ca. 1,5 bis 2 m Höhe.
1. Programm starten, Livebild prüfen.
2. Drohne langsam durch den Raum schwenken ("Raum analysieren"): alle Personen bekommen einen Rahmen, oben links steht die Anzahl.
3. Die gesuchte Person wird rot "WANTED ? (B/V)" mit "(Gesicht)".
4. Mit B bestätigen: dicker roter Rahmen, Eintrag im Protokoll.
5. Zusätzlich ein Video von einem Flug draussen zeigen: `python main.py --quelle flug.mp4`

## Starten
- Capture-Karte anschliessen, Walksnail-Empfänger per HDMI dran.
- `start.bat` doppelklicken oder im Terminal:
  ```
  python main.py --quelle 1
  ```
- `--quelle 0` ist meist die eingebaute Laptop-Kamera, `1` die Capture-Karte. Kommt ein schwarzes oder falsches Bild: 0, 1, 2 ausprobieren.
- Zum Testen ohne Drohne geht auch eine Videodatei: `python main.py --quelle flug.mp4`
- Demo-Video aufnehmen: `python main.py --quelle 1 --aufnahme demo.mp4`

**Tasten:** B bestätigen, V verwerfen, S Screenshot (Ordner `screenshots/`), A als Admin einlernen, W als Wanted einlernen, Q oder ESC beenden.

## Referenzbilder
- Fotos in `personen/admin/` und `personen/wanted/` legen (.jpg oder .png).
- **Am besten Ganzkörperfoto mit gut sichtbarem Gesicht von vorne**, in der Kleidung, die beim Test getragen wird. Dann kann die KI beides: Gesicht und Kleidung.
- 1 bis 3 Bilder pro Person (vorne, leicht seitlich). Der Dateiname erscheint im Protokoll.
- Beim Start zeigt das Programm pro Bild an, ob ein Gesicht gefunden wurde ("Gesicht + Kleidung") oder nicht ("nur Kleidung").
- Nur Testpersonen, die einverstanden sind (am besten schriftlich, siehe unten).

## So funktioniert es (für die VA)
1. **Personen finden:** YOLO11 (ein neuronales Netz, vortrainiert auf dem COCO-Datensatz) sucht im Bild nach der Klasse "person".
2. **Personen verfolgen:** ByteTrack gibt jeder Person eine feste Nummer (#1, #2 ...), auch wenn sie sich bewegt. So muss man eine Person nur einmal bestätigen.
3. **Das Gesicht:** YuNet (in OpenCV eingebaut) findet Gesichter. Ist ein Gesicht mindestens 30 Pixel breit, macht SFace daraus einen Merkmalsvektor (128 Zahlen) und vergleicht ihn mit den Referenzbildern (Kosinus-Ähnlichkeit, Schwelle 0.363). Ein Gesicht, das zu niemandem passt, macht die Person zum CITIZEN.
4. **Kleidung (nur wenn eingeschaltet, `NUR_GESICHT = False`):** Ist kein Gesicht sichtbar (zu weit weg, Rücken, aus der Luft), wird die Person in Ober- und Unterkörper geteilt und die **Farbverteilung im HSV-Farbraum** verglichen. Ab 55 % Ähnlichkeit gilt sie als Treffer.
5. **Gegen Flackern:** Über die letzten 15 Bilder wird abgestimmt. Ein Gesichts-Entscheid zählt dreifach. Im Rahmen steht, wie entschieden wurde: "(Gesicht)" oder "(Kleidung)".
6. **Mensch entscheidet:** WANTED muss bestätigt werden.
7. **Protokoll:** Jede Erkennung und Bestätigung landet mit Uhrzeit in `protokoll/treffer_....csv`. Es werden keine Bilder gespeichert.

### Wann Gesicht, wann Kleidung? (wichtig für die VA)
- Die Walksnail-Kamera hat ein sehr weites Sichtfeld (160 Grad). Ein Gesicht hat darum im Bild ungefähr: 2 m Abstand ca. 65 px, 3 m ca. 43 px, 5 m ca. 26 px, 10 m ca. 13 px.
- **Im Zimmer (2 bis 3 m) funktioniert die Gesichtserkennung.** Draussen aus der Luft (ab ca. 5 m) ist das Gesicht zu klein, dann übernimmt automatisch die Kleidung.
- Genau diesen Übergang könnt ihr in der VA zeigen und messen.

### Datenschutz
Gesichtsmerkmale sind biometrische Daten und im Schweizer Datenschutzgesetz besonders geschützt (Art. 5 DSG). Für das Projekt heisst das:
- Nur Testpersonen, die ausdrücklich einverstanden sind. Unbeteiligte nicht filmen.
- Das Programm speichert die Merkmale nur im Arbeitsspeicher, nicht auf der Festplatte. Referenzfotos nach dem Projekt löschen.

### Grenzen (ehrlich in die VA schreiben)
- Gesicht: nur von vorne oder leicht seitlich, gutes Licht, nicht zu weit weg.
- Kleidung: zwei Personen mit ähnlicher Kleidung werden verwechselt. Darum die Bestätigung.
- Sehr kleine Personen (unter 40 Pixel hoch) werden nicht verglichen und bleiben CITIZEN.
- Das OSD des Flight Controllers ist im HDMI-Bild sichtbar. Wenn es stört: in ArduPilot einen leeren OSD-Bildschirm anlegen.

## Einstellungen
Alles in `einstellungen.py`:
- `SCHWELLE` (0.55): höher = strenger, weniger falsche Treffer.
- `MIN_HOEHE_PX` (40): ab welcher Grösse die Kleidung verglichen wird.
- `GESICHT_SCHWELLE` (0.363): höher = strenger beim Gesicht.
- `MIN_GESICHT_PX` (24): ab welcher Gesichtsbreite das Gesicht verglichen wird.
- `NUR_GESICHT` (True): nur das Gesicht entscheidet.
- `GESICHT_INTERVALL` (4): wie oft eine bekannte Person neu verglichen wird.
- `BILDGROESSE` (640): 960 findet kleinere Personen, ist aber langsamer.
- `FARBEN`: Achtung, OpenCV schreibt Farben als (Blau, Grün, Rot).

**Tipp für die VA:** Testperson in 1, 2, 3, 5, 10, 20 m hinstellen und notieren, ab wann sie erkannt wird und ob "(Gesicht)" oder "(Kleidung)" entscheidet. Das ist eine starke, messbare Auswertung.

## Geschwindigkeit (Version 3)
Oben links stehen die FPS und wie lange YOLO und die Gesichtserkennung pro Bild brauchen. Das ist auch eine gute Messung für die VA.

Was Version 3 schneller macht:
1. **OpenVINO:** Beim ersten Start wird YOLO einmalig für Intel-Prozessoren umgewandelt (Ordner `yolo11n_480_openvino_model`). Das dauert etwa eine Minute, danach läuft YOLO 2 bis 4 mal schneller. Braucht `pip install openvino` (in `installieren.bat` enthalten).
2. **Kamera im eigenen Thread:** Die KI wartet nicht mehr auf die Kamera, sondern nimmt immer das neuste Bild.
3. **Kleinere Eingangsgrösse:** 480 statt 640 Pixel für YOLO. Im Zimmer sind Personen gross genug.
4. **Gesichter im verkleinerten Bild suchen:** YuNet sucht auf 640 Pixel Breite, verglichen wird auf dem Originalbild.
5. **Gesicht nicht jedes Bild neu vergleichen:** Der Vergleich (SFace) ist der langsamste Schritt. Eine Person wird nur jedes 4. Bild neu verglichen, höchstens 2 Vergleiche pro Bild.

Noch mehr Tempo (in `einstellungen.py`):
- `GERAET = "intel:gpu"` lässt YOLO auf der Intel-Grafik laufen (falls vorhanden).
- `BILDGROESSE = 416` oder `--bildgroesse 416`.
- Kamera-Auflösung kleiner: `--breite 960 --hoehe 540`.
- Im Test: von ca. 6 auf ca. 18 FPS auf derselben Maschine.

## Dateien
| Datei | Inhalt |
|---|---|
| `main.py` | Hauptprogramm: Bild holen, erkennen, zeichnen, Tasten |
| `rollen.py` | Referenzbilder laden, Kleider-Signatur, Zuordnung |
| `gesicht.py` | Gesichter finden (YuNet) und vergleichen (SFace) |
| `modelle/` | die beiden Gesichtsmodelle von OpenCV (Apache-2.0-Lizenz) |
| `einstellungen.py` | alle Werte und Farben |
| `start.bat` | Doppelklick-Start unter Windows |

## Nächste Schritte nach der VA
Gebiet automatisch abfliegen, Treffer auf der Karte, Folgen mit Mindestabstand: siehe Rechercheplan. Die Steuerung läuft dann über MAVLink (ArduPilot) via ELRS-Backpack des RadioMaster Boxer.
