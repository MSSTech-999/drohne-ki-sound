"""Drohnen-KI: Personenerkennung im Livebild mit Rollen (Version 3).

Ablauf pro Bild:
1. Bild von Kamera, Capture-Karte oder Videodatei holen (eigener Thread, damit
   die KI nie auf die Kamera warten muss).
2. YOLO findet Personen, ByteTrack gibt jeder Person eine feste Nummer.
3. YuNet findet alle Gesichter, SFace vergleicht sie mit den Referenzfotos.
   Eine bekannte Person wird nur jedes 4. Bild neu verglichen (spart Zeit).
4. Über mehrere Entscheide wird abgestimmt (gegen Flackern).
5. Rahmen zeichnen: Admin grün, Wanted rot, Citizen blau.
6. Wanted muss vom Menschen bestätigt werden (Taste B) oder wird verworfen (V).

Start:  python main.py --quelle 0                (Laptop-Kamera)
        python main.py --quelle 1                (Capture-Karte)
        python main.py --quelle flug.mp4         (Videodatei)
Tasten: B bestätigen, V verwerfen, A als Admin einlernen, W als Wanted einlernen,
        S Screenshot, Q oder ESC beenden
"""

import argparse
import csv
import platform
import shutil
import threading
import time
from collections import Counter, deque
from datetime import datetime
from pathlib import Path

import cv2
from ultralytics import YOLO

import einstellungen as E
from gesicht import Gesichter, gesichter_zuteilen
from rollen import Referenzen, signatur_berechnen


# ---------------------------------------------------------------------------
# Videoquelle
# ---------------------------------------------------------------------------
class KameraLeser:
    """Liest die Kamera in einem eigenen Thread und hält immer nur das neuste Bild.

    Warum? cap.read() wartet, bis die Kamera das nächste Bild liefert. Ohne
    Thread wartet die KI jedes Mal mit. Mit Thread holt sich die KI einfach
    das aktuellste Bild, und Kamera und KI arbeiten gleichzeitig.
    """

    def __init__(self, cap: cv2.VideoCapture):
        self.cap = cap
        self.bild = None
        self.nummer = 0
        self.laeuft = True
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self._lesen, daemon=True)
        self.thread.start()

    def _lesen(self):
        while self.laeuft:
            ok, bild = self.cap.read()
            if not ok:
                time.sleep(0.01)
                continue
            with self.lock:
                self.bild, self.nummer = bild, self.nummer + 1

    def read(self, letzte_nummer: int):
        """Wartet kurz, bis ein neues Bild da ist, und gibt (bild, nummer) zurück."""
        ende = time.time() + 2.0
        while time.time() < ende:
            with self.lock:
                if self.nummer != letzte_nummer and self.bild is not None:
                    return self.bild, self.nummer
            time.sleep(0.002)
        return None, letzte_nummer

    def stop(self):
        self.laeuft = False
        self.thread.join(timeout=1)
        self.cap.release()


def quelle_oeffnen(quelle: str, breite: int, hoehe: int, schnittstelle: str = "auto"):
    """Öffnet eine Kamera (Zahl) oder eine Videodatei (Pfad).

    Die Capture-Karte meldet sich unter Windows wie eine Webcam. Meist ist die
    eingebaute Laptop-Kamera 0 und die Capture-Karte 1. Einfach ausprobieren.
    """
    if quelle.isdigit():
        # Mit --schnittstelle msmf geht es bei manchen eingebauten Laptop-Kameras besser.
        backend = {"dshow": cv2.CAP_DSHOW, "msmf": cv2.CAP_MSMF}.get(schnittstelle)
        if backend is None:
            backend = cv2.CAP_DSHOW if platform.system() == "Windows" else cv2.CAP_ANY
        cap = cv2.VideoCapture(int(quelle), backend)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, breite)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, hoehe)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if not cap.isOpened():
            raise SystemExit(f"Kamera {quelle} lässt sich nicht öffnen.")
        return cap, True
    cap = cv2.VideoCapture(quelle)
    if not cap.isOpened():
        raise SystemExit(f"Videodatei '{quelle}' lässt sich nicht öffnen.")
    return cap, False


# ---------------------------------------------------------------------------
# Modell laden (mit OpenVINO, falls vorhanden)
# ---------------------------------------------------------------------------
def modell_laden(name: str, bildgroesse: int) -> YOLO:
    """Lädt YOLO. Auf Intel-Laptops wird es einmalig für OpenVINO umgewandelt.

    OpenVINO ist Intels Laufzeit für neuronale Netze. Es nutzt die Befehle des
    Prozessors besser aus als PyTorch und ist darum deutlich schneller.
    """
    if not (E.OPENVINO and name.endswith(".pt")):
        return YOLO(name)
    try:
        import openvino  # noqa: F401
    except ImportError:
        print("  OpenVINO nicht installiert (pip install openvino), nutze normales Modell.")
        return YOLO(name)
    ziel = Path(f"{Path(name).stem}_{bildgroesse}_openvino_model")  # Endung "_openvino_model" braucht Ultralytics
    if not ziel.exists():
        print(f"  Wandle Modell einmalig für OpenVINO um ({bildgroesse} px) ...")
        pfad = YOLO(name).export(format="openvino", imgsz=bildgroesse, half=False, verbose=False)
        shutil.move(str(pfad), str(ziel))
    print(f"  Nutze OpenVINO-Modell: {ziel}")
    return YOLO(str(ziel), task="detect")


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
        self.letzte_pruefung = -999               # Bildnummer des letzten Gesichtsvergleichs
        self.gesicht_gesehen = False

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
        self.writer.writerow(["zeit", "person_id", "rolle", "aehnlichkeit", "referenz", "methode", "ereignis"])

    def schreiben(self, pid, person: Person, ereignis: str):
        if self.datei:
            self.writer.writerow([datetime.now().strftime("%H:%M:%S"), pid, person.rolle,
                                  f"{person.aehnlichkeit:.2f}", person.referenz, person.methode, ereignis])
            self.datei.flush()

    def schliessen(self):
        if self.datei:
            self.datei.close()


def referenz_speichern(bild, rolle: str, ordner: str) -> Path:
    """Speichert das aktuelle Kamerabild als Referenzfoto für eine Rolle."""
    ziel = Path(ordner) / rolle
    ziel.mkdir(parents=True, exist_ok=True)
    pfad = ziel / datetime.now().strftime("kamera_%H-%M-%S.jpg")
    ok, daten = cv2.imencode(".jpg", bild)
    if ok:
        daten.tofile(str(pfad))   # funktioniert auch mit Umlauten im Pfad
    return pfad


# ---------------------------------------------------------------------------
# Zeichnen
# ---------------------------------------------------------------------------
def text_mit_hintergrund(bild, text, x, y, farbe, skala=0.55):
    (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, skala, 1)
    y = max(th + 6, y)
    cv2.rectangle(bild, (x, y - th - 6), (x + tw + 6, y + base - 2), farbe, -1)
    cv2.putText(bild, text, (x + 3, y - 4), cv2.FONT_HERSHEY_SIMPLEX, skala, (255, 255, 255), 1, cv2.LINE_AA)


def anzeige_rolle(person: Person) -> str:
    if person.rolle == "wanted" and person.status == "verworfen":
        return "citizen"
    return person.rolle


def person_zeichnen(bild, box, pid, person: Person, gesicht=None):
    x1, y1, x2, y2 = (int(v) for v in box)
    rolle = anzeige_rolle(person)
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
    elif E.NUR_GESICHT and not person.gesicht_gesehen:
        label += " (kein Gesicht)"
    if pid is not None:
        label = f"#{pid} {label}"

    cv2.rectangle(bild, (x1, y1), (x2, y2), farbe, dicke)
    if gesicht is not None:
        gx, gy, gb, gh = (int(v) for v in gesicht[:4])
        cv2.rectangle(bild, (gx, gy), (gx + gb, gy + gh), farbe, 1)
    text_mit_hintergrund(bild, label, x1, y1, farbe)


def legende_zeichnen(bild, fps, zeiten, zaehler, offen_pid):
    y = 24
    text_mit_hintergrund(bild, f"Drohnen-KI  {fps:4.1f} FPS", 8, y, (40, 40, 40))
    y += 22
    text_mit_hintergrund(bild, f"YOLO {zeiten['yolo']:3.0f} ms | Gesicht {zeiten['gesicht']:3.0f} ms",
                         8, y, (70, 70, 70), 0.45)
    for rolle in ("admin", "wanted", "citizen"):
        y += 24
        text_mit_hintergrund(bild, f"{E.NAMEN[rolle]}: {zaehler.get(rolle, 0)}", 8, y, E.FARBEN[rolle])
    y += 24
    text_mit_hintergrund(bild, "A = als Admin, W = als Wanted einlernen", 8, y, (90, 90, 90), 0.45)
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
    p.add_argument("--modell", default=E.MODELL)
    p.add_argument("--bildgroesse", type=int, default=E.BILDGROESSE)
    p.add_argument("--breite", type=int, default=1280, help="gewünschte Kamera-Auflösung")
    p.add_argument("--hoehe", type=int, default=720)
    p.add_argument("--schnittstelle", default="auto", choices=["auto", "dshow", "msmf"],
                   help="Windows-Kameraschnittstelle (bei schwarzem Bild msmf probieren)")
    p.add_argument("--referenzen", default=E.REFERENZ_ORDNER)
    p.add_argument("--aufnahme", help="Ergebnis zusätzlich als Video speichern, z. B. demo.mp4")
    p.add_argument("--ohne-fenster", action="store_true", help="Kein Fenster (nur mit --aufnahme sinnvoll)")
    p.add_argument("--kein-protokoll", action="store_true")
    args = p.parse_args()

    print("Lade Modell ...")
    modell = modell_laden(args.modell, args.bildgroesse)
    gesichter = Gesichter(E.MODELL_ORDNER)
    print("Lade Referenzbilder ...")
    referenzen = Referenzen(args.referenzen, modell, gesichter)
    if not referenzen.hat_gesichter:
        print("  Noch keine Referenz mit Gesicht: mit A oder W einlernen.")

    cap, ist_kamera = quelle_oeffnen(args.quelle, args.breite, args.hoehe, args.schnittstelle)
    leser = KameraLeser(cap) if ist_kamera else None
    bildnummer = 0
    protokoll = Protokoll(not args.kein_protokoll)
    personen: dict[int, Person] = {}
    offene: deque[int] = deque()
    schreiber = None
    fps, t_alt = 0.0, time.time()
    zeiten = {"yolo": 0.0, "gesicht": 0.0}
    track_args = dict(persist=True, classes=[E.PERSON_KLASSE], imgsz=args.bildgroesse,
                      conf=E.KONFIDENZ, tracker="bytetrack.yaml", verbose=False)
    if E.GERAET:
        track_args["device"] = E.GERAET

    if not args.ohne_fenster:
        cv2.namedWindow("Drohnen-KI", cv2.WINDOW_NORMAL)

    while True:
        # 1: Bild holen
        if leser:
            bild, bildnummer = leser.read(bildnummer)
            if bild is None:
                print("Die Kamera liefert keine Bilder.")
                break
        else:
            ok, bild = cap.read()
            if not ok:
                print("Keine Bilder mehr von der Quelle.")
                break
            bildnummer += 1

        # 2: Personen finden und verfolgen
        t0 = time.perf_counter()
        ergebnis = modell.track(bild, **track_args)[0]
        zeiten["yolo"] = 0.8 * zeiten["yolo"] + 0.2 * (time.perf_counter() - t0) * 1000
        boxen = ergebnis.boxes.xyxy.cpu().numpy() if len(ergebnis.boxes) else []
        ids = (ergebnis.boxes.id.int().cpu().tolist()
               if len(ergebnis.boxes) and ergebnis.boxes.id is not None else [None] * len(boxen))

        # 3: Gesichter finden und den Personen zuteilen
        t0 = time.perf_counter()
        alle_gesichter = gesichter.finden(bild)
        zugeteilt, freie_gesichter = gesichter_zuteilen(alle_gesichter, boxen)

        anzeige = bild.copy()
        zaehler = Counter()
        vergleiche = 0   # Anzahl Gesichtsvergleiche in diesem Bild

        for i, (box, pid) in enumerate(zip(boxen, ids)):
            person = personen.setdefault(pid, Person()) if pid is not None else Person()
            gesicht = zugeteilt.get(i)

            if gesicht is not None and gesicht[2] >= E.MIN_GESICHT_PX and referenzen.hat_gesichter:
                person.gesicht_gesehen = True
                # Bekannte Person nicht jedes Bild neu vergleichen
                faellig = (bildnummer - person.letzte_pruefung >= E.GESICHT_INTERVALL
                           or len(person.stimmen) < E.GESICHT_GEWICHT * 2)
                if faellig and vergleiche < E.GESICHT_MAX_PRO_BILD:
                    vergleiche += 1
                    person.letzte_pruefung = bildnummer
                    rolle, wert, ref = referenzen.zuordnen_gesicht(gesichter.merkmal(bild, gesicht))
                    person.stimmen.extend([rolle] * E.GESICHT_GEWICHT)
                    if rolle != "citizen":
                        person.aehnlichkeit, person.referenz, person.methode = wert, ref, "Gesicht"
            elif not E.NUR_GESICHT and box[3] - box[1] >= E.MIN_HOEHE_PX and referenzen.liste:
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
            zaehler[anzeige_rolle(person)] += 1

        # Gesichter ohne erkannte Person (z. B. sehr nah an der Kamera)
        for g in freie_gesichter:
            if g[2] < E.MIN_GESICHT_PX or not referenzen.hat_gesichter:
                continue
            gx, gy, gb, gh = g[:4]
            box = (gx - gb * 0.3, gy - gh * 0.3, gx + gb * 1.3, gy + gh * 1.5)
            einzel = Person()
            einzel.gesicht_gesehen = True
            einzel.rolle, einzel.aehnlichkeit, einzel.referenz = referenzen.zuordnen_gesicht(gesichter.merkmal(bild, g))
            einzel.methode = "Gesicht"
            if einzel.rolle == "wanted":
                einzel.status = "offen"
            person_zeichnen(anzeige, box, None, einzel, g)
            zaehler[einzel.rolle] += 1
        zeiten["gesicht"] = 0.8 * zeiten["gesicht"] + 0.2 * (time.perf_counter() - t0) * 1000

        # Offene Bestätigungen aufräumen
        while offene and (offene[0] not in personen or personen[offene[0]].status != "offen"):
            offene.popleft()
        offen_pid = offene[0] if offene else None

        jetzt = time.time()
        fps = 0.9 * fps + 0.1 * (1.0 / max(jetzt - t_alt, 1e-6))
        t_alt = jetzt
        legende_zeichnen(anzeige, fps, zeiten, zaehler, offen_pid)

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

    if leser:
        leser.stop()
    else:
        cap.release()
    if schreiber:
        schreiber.release()
    protokoll.schliessen()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
