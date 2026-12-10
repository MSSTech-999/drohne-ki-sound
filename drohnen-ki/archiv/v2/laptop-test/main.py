"""Drohnen-KI (Laptop-Test): Personenerkennung mit der Laptop-Kamera.

Gleich wie die Drohnen-Version, zusätzlich:
- Taste A: aktuelles Bild als Referenz für ADMIN speichern
- Taste W: aktuelles Bild als Referenz für WANTED speichern
So kann man sich selbst in Sekunden als Admin oder Wanted einlernen.

Personenerkennung im Livebild mit Rollen.

Ablauf pro Bild:
1. Bild von der Capture-Karte (oder Videodatei) holen.
2. YOLO findet Personen, ByteTrack gibt jeder Person eine feste ID.
3. Für jede Person: Ist ein Gesicht gross genug, wird es mit den Referenzbildern
   verglichen. Sonst (zu weit weg, Rücken) wird die Kleidung verglichen.
4. Über mehrere Bilder wird abgestimmt (gegen Flackern).
5. Rahmen zeichnen: Admin grün, Wanted rot, Citizen blau.
6. Wanted muss vom Menschen bestätigt werden (Taste B) oder wird verworfen (V).

Start:  python main.py                (Kamera/Capture-Karte 0)
        python main.py --quelle 1     (andere Capture-Karte)
        python main.py --quelle flug.mp4
Tasten: B bestätigen, V verwerfen, S Screenshot, Q oder ESC beenden,
        A als Admin einlernen, W als Wanted einlernen
"""

import argparse
import csv
import platform
import time
from collections import Counter, deque
from datetime import datetime
from pathlib import Path

import cv2
from ultralytics import YOLO

import einstellungen as E
from gesicht import Gesichter, gesicht_zu_person
from rollen import Referenzen, signatur_berechnen


# ---------------------------------------------------------------------------
# Videoquelle
# ---------------------------------------------------------------------------
def quelle_oeffnen(quelle: str, breite: int, hoehe: int, schnittstelle: str = "auto") -> cv2.VideoCapture:
    """Öffnet eine Kamera (Zahl) oder eine Videodatei (Pfad).

    Die Capture-Karte meldet sich unter Windows wie eine Webcam. Meist ist die
    eingebaute Laptop-Kamera 0 und die Capture-Karte 1. Einfach ausprobieren.
    """
    if quelle.isdigit():
        index = int(quelle)
        # DirectShow ist unter Windows bei Capture-Karten zuverlässiger.
        # Mit --schnittstelle msmf geht es bei manchen eingebauten Laptop-Kameras besser.
        backend = {"dshow": cv2.CAP_DSHOW, "msmf": cv2.CAP_MSMF}.get(schnittstelle)
        if backend is None:
            backend = cv2.CAP_DSHOW if platform.system() == "Windows" else cv2.CAP_ANY
        cap = cv2.VideoCapture(index, backend)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, breite)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, hoehe)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # immer das neuste Bild, weniger Verzögerung
    else:
        cap = cv2.VideoCapture(quelle)
    if not cap.isOpened():
        raise SystemExit(f"Videoquelle '{quelle}' lässt sich nicht öffnen.")
    return cap


# ---------------------------------------------------------------------------
# Zustand pro verfolgter Person
# ---------------------------------------------------------------------------
class Person:
    def __init__(self):
        self.stimmen = deque(maxlen=E.VERLAUF)   # letzte Rollen-Entscheide
        self.aehnlichkeit = 0.0
        self.referenz = ""
        self.rolle = "citizen"                   # stabile Rolle nach Abstimmung
        self.methode = ""                         # "Gesicht" oder "Kleidung"
        self.status = None                        # bei wanted: "offen", "bestaetigt", "verworfen"

    def abstimmen(self) -> str:
        if not self.stimmen:
            return "citizen"
        rolle, anzahl = Counter(self.stimmen).most_common(1)[0]
        if anzahl / len(self.stimmen) >= E.MIN_STIMMEN:
            self.rolle = rolle
        return self.rolle


class Protokoll:
    """Schreibt Ereignisse (keine Bilder) in eine CSV-Datei."""

    def __init__(self, aktiv: bool):
        self.datei = None
        if not aktiv:
            return
        Path(E.PROTOKOLL_ORDNER).mkdir(exist_ok=True)
        name = datetime.now().strftime("treffer_%Y-%m-%d_%H-%M-%S.csv")
        self.datei = open(Path(E.PROTOKOLL_ORDNER) / name, "w", newline="", encoding="utf-8")
        self.writer = csv.writer(self.datei, delimiter=";")
        self.writer.writerow(["zeit", "person_id", "rolle", "aehnlichkeit", "referenz", "ereignis"])

    def schreiben(self, pid, person: Person, ereignis: str):
        if self.datei:
            self.writer.writerow([datetime.now().strftime("%H:%M:%S"), pid, person.rolle,
                                  f"{person.aehnlichkeit:.2f}", person.referenz, ereignis])
            self.datei.flush()

    def schliessen(self):
        if self.datei:
            self.datei.close()


# ---------------------------------------------------------------------------
# Zeichnen
# ---------------------------------------------------------------------------
def text_mit_hintergrund(bild, text, x, y, farbe, skala=0.55):
    (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, skala, 1)
    y = max(th + 6, y)
    cv2.rectangle(bild, (x, y - th - 6), (x + tw + 6, y + base - 2), farbe, -1)
    cv2.putText(bild, text, (x + 3, y - 4), cv2.FONT_HERSHEY_SIMPLEX, skala, (255, 255, 255), 1, cv2.LINE_AA)


def person_zeichnen(bild, box, pid, person: Person, gesicht=None):
    x1, y1, x2, y2 = (int(v) for v in box)
    rolle = person.rolle
    if rolle == "wanted" and person.status == "verworfen":
        rolle = "citizen"
    farbe = E.FARBEN[rolle]
    dicke = 2

    label = E.NAMEN[rolle]
    if rolle == "wanted":
        if person.status == "bestaetigt":
            dicke = 4
        else:
            label += " ? (B/V)"
    if rolle != "citizen":
        label += f" {person.aehnlichkeit:.0%} ({person.methode})"
    if pid is not None:
        label = f"#{pid} {label}"

    cv2.rectangle(bild, (x1, y1), (x2, y2), farbe, dicke)
    if gesicht is not None:
        gx, gy, gb, gh = (int(v) for v in gesicht[:4])
        cv2.rectangle(bild, (gx, gy), (gx + gb, gy + gh), farbe, 1)
    text_mit_hintergrund(bild, label, x1, y1, farbe)


def referenz_speichern(bild, rolle: str, ordner: str) -> Path:
    """Speichert das aktuelle Kamerabild als Referenzfoto für eine Rolle."""
    ziel = Path(ordner) / rolle
    ziel.mkdir(parents=True, exist_ok=True)
    pfad = ziel / datetime.now().strftime("kamera_%H-%M-%S.jpg")
    ok, daten = cv2.imencode(".jpg", bild)
    if ok:
        daten.tofile(str(pfad))   # funktioniert auch mit Umlauten im Pfad
    return pfad


def legende_zeichnen(bild, fps, zaehler, offen_pid):
    y = 24
    text_mit_hintergrund(bild, f"Drohnen-KI  {fps:4.1f} FPS", 8, y, (40, 40, 40))
    for rolle in ("admin", "wanted", "citizen"):
        y += 24
        text_mit_hintergrund(bild, f"{E.NAMEN[rolle]}: {zaehler.get(rolle, 0)}", 8, y, E.FARBEN[rolle])
    y += 24
    text_mit_hintergrund(bild, "A = mich als Admin, W = als Wanted einlernen", 8, y, (90, 90, 90), 0.45)
    if offen_pid is not None:
        h = bild.shape[0]
        text_mit_hintergrund(bild, f"WANTED erkannt (#{offen_pid}): B = bestaetigen, V = verwerfen",
                             8, h - 12, E.FARBEN["wanted"], 0.7)


# ---------------------------------------------------------------------------
# Hauptprogramm
# ---------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(description="Drohnen-KI: Personenerkennung mit Rollen")
    p.add_argument("--quelle", default="0", help="Kameraindex (0, 1, ...) oder Videodatei")
    p.add_argument("--modell", default=E.MODELL, help="yolo11n.pt oder OpenVINO-Ordner")
    p.add_argument("--bildgroesse", type=int, default=E.BILDGROESSE)
    p.add_argument("--breite", type=int, default=1280, help="Auflösung der Capture-Karte")
    p.add_argument("--hoehe", type=int, default=720)
    p.add_argument("--referenzen", default=E.REFERENZ_ORDNER)
    p.add_argument("--aufnahme", help="Ergebnis zusätzlich als Video speichern, z. B. demo.mp4")
    p.add_argument("--ohne-fenster", action="store_true", help="Kein Fenster (nur mit --aufnahme sinnvoll)")
    p.add_argument("--kein-protokoll", action="store_true")
    p.add_argument("--schnittstelle", default="auto", choices=["auto", "dshow", "msmf"],
                   help="Windows-Kameraschnittstelle (bei schwarzem Bild msmf probieren)")
    p.add_argument("--ohne-gesicht", action="store_true", help="Nur Kleidung vergleichen")
    args = p.parse_args()

    print("Lade Modell ...")
    modell = YOLO(args.modell)
    gesichter = None
    if not args.ohne_gesicht:
        try:
            gesichter = Gesichter(E.MODELL_ORDNER)
        except FileNotFoundError as fehler:
            print(f"  [!] {fehler} Es wird nur die Kleidung verglichen.")
    print("Lade Referenzbilder ...")
    referenzen = Referenzen(args.referenzen, modell, gesichter)
    if not referenzen.liste:
        print("  Keine Referenzbilder gefunden: alle Personen werden als CITIZEN angezeigt.")

    cap = quelle_oeffnen(args.quelle, args.breite, args.hoehe, args.schnittstelle)
    protokoll = Protokoll(not args.kein_protokoll)
    personen: dict[int, Person] = {}
    offene: deque[int] = deque()          # Wanted-Treffer, die auf Bestätigung warten
    schreiber = None
    fps, t_alt = 0.0, time.time()

    if not args.ohne_fenster:
        cv2.namedWindow("Drohnen-KI", cv2.WINDOW_NORMAL)

    while True:
        ok, bild = cap.read()
        if not ok:
            print("Keine Bilder mehr von der Quelle.")
            break

        # 1+2: Personen finden und verfolgen
        ergebnis = modell.track(bild, persist=True, classes=[E.PERSON_KLASSE],
                                imgsz=args.bildgroesse, conf=E.KONFIDENZ,
                                tracker="bytetrack.yaml", verbose=False)[0]
        boxen = ergebnis.boxes.xyxy.cpu().numpy() if len(ergebnis.boxes) else []
        ids = (ergebnis.boxes.id.int().cpu().tolist()
               if len(ergebnis.boxes) and ergebnis.boxes.id is not None else [None] * len(boxen))

        anzeige = bild.copy()
        zaehler = Counter()
        # Gesichter einmal pro Bild suchen (schneller als pro Person)
        mit_gesicht = gesichter is not None and referenzen.hat_gesichter
        alle_gesichter = gesichter.finden(bild) if mit_gesicht else []

        for box, pid in zip(boxen, ids):
            person = personen.setdefault(pid, Person()) if pid is not None else Person()

            # 3a: Gesicht vergleichen, wenn eines gross genug ist
            gesicht = gesicht_zu_person(alle_gesichter, box) if mit_gesicht else None
            if gesicht is not None and gesicht[2] >= E.MIN_GESICHT_PX:
                merkmal = gesichter.merkmal(bild, gesicht)
                rolle, wert, ref = referenzen.zuordnen_gesicht(merkmal)
                person.stimmen.extend([rolle] * E.GESICHT_GEWICHT)
                if rolle != "citizen":
                    person.aehnlichkeit, person.referenz, person.methode = wert, ref, "Gesicht"
            # 3b: sonst Kleider-Signatur vergleichen (nur wenn die Person gross genug ist)
            elif box[3] - box[1] >= E.MIN_HOEHE_PX and referenzen.liste:
                sig = signatur_berechnen(bild, box)
                if sig is not None:
                    rolle, wert, ref = referenzen.zuordnen(sig)
                    person.stimmen.append(rolle)
                    if rolle != "citizen":
                        person.aehnlichkeit, person.referenz, person.methode = wert, ref, "Kleidung"

            # 4: abstimmen
            alte_rolle = person.rolle
            person.abstimmen()
            if pid is not None and person.rolle != alte_rolle:
                protokoll.schreiben(pid, person, "erkannt")
            if person.rolle == "wanted" and person.status is None and pid is not None:
                person.status = "offen"
                offene.append(pid)

            # 5: zeichnen
            person_zeichnen(anzeige, box, pid, person, gesicht)
            angezeigt = "citizen" if person.status == "verworfen" else person.rolle
            zaehler[angezeigt] += 1

        # Offene Bestätigungen aufräumen (Person verschwunden oder schon entschieden)
        while offene and (offene[0] not in personen or personen[offene[0]].status != "offen"):
            offene.popleft()
        offen_pid = offene[0] if offene else None

        jetzt = time.time()
        fps = 0.9 * fps + 0.1 * (1.0 / max(jetzt - t_alt, 1e-6))
        t_alt = jetzt
        legende_zeichnen(anzeige, fps, zaehler, offen_pid)

        if args.aufnahme:
            if schreiber is None:
                h, w = anzeige.shape[:2]
                quelle_fps = cap.get(cv2.CAP_PROP_FPS) or 25
                schreiber = cv2.VideoWriter(args.aufnahme, cv2.VideoWriter_fourcc(*"mp4v"), quelle_fps, (w, h))
            schreiber.write(anzeige)

        if args.ohne_fenster:
            continue

        # 6: Tasten
        cv2.imshow("Drohnen-KI", anzeige)
        taste = cv2.waitKey(1) & 0xFF
        if taste in (ord("q"), 27):
            break
        if taste == ord("s"):
            Path(E.SCREENSHOT_ORDNER).mkdir(exist_ok=True)
            pfad = Path(E.SCREENSHOT_ORDNER) / datetime.now().strftime("bild_%H-%M-%S.png")
            cv2.imwrite(str(pfad), anzeige)
            print(f"Screenshot: {pfad}")
        if taste in (ord("a"), ord("w")):
            rolle = "admin" if taste == ord("a") else "wanted"
            pfad = referenz_speichern(bild, rolle, args.referenzen)
            print(f"Neues Referenzbild für {rolle}: {pfad}")
            print("Lade Referenzbilder neu ...")
            referenzen = Referenzen(args.referenzen, modell, gesichter)
            personen.clear()      # alle Personen neu bewerten
            offene.clear()
        if offen_pid is not None and taste in (ord("b"), ord("v")):
            person = personen[offen_pid]
            person.status = "bestaetigt" if taste == ord("b") else "verworfen"
            protokoll.schreiben(offen_pid, person, person.status)
            print(f"Person #{offen_pid}: {person.status}")

    cap.release()
    if schreiber:
        schreiber.release()
    protokoll.schliessen()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
