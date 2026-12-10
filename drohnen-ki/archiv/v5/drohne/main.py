"""Drohnen-KI: Personenerkennung im Livebild mit Rollen (Version 4).

Neu in Version 4: Anzeige und KI laufen getrennt.
- Die ANZEIGE zeigt jedes Kamerabild (flüssig, so schnell wie die Kamera).
- Die KI rechnet in einem eigenen Thread so schnell sie kann und liefert nur
  die Rahmen. Die Anzeige zeichnet immer die neusten Rahmen auf das Livebild.
Oben links stehen darum zwei Werte: Kamera-FPS und KI-FPS.

Ablauf der KI pro Bild:
1. Neustes Bild von Kamera oder Capture-Karte nehmen (Lese-Thread).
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
import numpy as np
from ultralytics import YOLO

import einstellungen as E
from gesicht import Gesichter, gesichter_zuteilen
from rollen import Referenzen, signatur_berechnen
from ton import Ton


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


def quelle_oeffnen(quelle: str, breite: int, hoehe: int, schnittstelle: str = "auto", kamera_fps: int = 0):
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
        mjpg = cv2.VideoWriter_fourcc(*"MJPG")
        # Reihenfolge ist wichtig: Format, Auflösung, FPS. Danach das Format nochmals
        # setzen, weil manche Treiber es beim Ändern der Auflösung zurücksetzen.
        # Unkomprimiert (YUY2) passt 720p über USB 2.0 oft nur mit ca. 10 FPS durch,
        # komprimiert (MJPG) schaffen die meisten Webcams 30 FPS.
        if E.KAMERA_MJPG:
            cap.set(cv2.CAP_PROP_FOURCC, mjpg)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, breite)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, hoehe)
        if kamera_fps:
            cap.set(cv2.CAP_PROP_FPS, kamera_fps)
        if E.KAMERA_MJPG:
            cap.set(cv2.CAP_PROP_FOURCC, mjpg)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if E.KAMERA_BELICHTUNG is not None:
            # Feste Belichtung: Die Kamera darf im Dunkeln nicht länger belichten
            # und bleibt darum bei ihren FPS (das Bild wird aber dunkler).
            cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.25)
            cap.set(cv2.CAP_PROP_EXPOSURE, E.KAMERA_BELICHTUNG)
        if not cap.isOpened():
            raise SystemExit(f"Kamera {quelle} lässt sich nicht öffnen.")
        fourcc = int(cap.get(cv2.CAP_PROP_FOURCC))
        format_name = "".join(chr((fourcc >> 8 * i) & 0xFF) for i in range(4)).strip() or "?"
        print(f"Kamera {quelle}: {int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))}x{int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))}, "
              f"{cap.get(cv2.CAP_PROP_FPS):.0f} FPS laut Treiber, Format {format_name}")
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


def rahmen_info(box, pid, person: Person, gesicht=None) -> dict:
    """Berechnet, wie ein Rahmen aussehen soll (Farbe, Dicke, Text).

    Die KI erstellt diese Infos, die Anzeige zeichnet sie nur noch. So muss die
    Anzeige nichts über Personen wissen und bleibt schnell.
    """
    rolle = anzeige_rolle(person)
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
    return {
        "box": tuple(int(v) for v in box),
        "gesicht": None if gesicht is None else tuple(int(v) for v in gesicht[:4]),
        "farbe": E.FARBEN[rolle],
        "dicke": dicke,
        "label": label,
    }


def rahmen_zeichnen(bild, info: dict):
    x1, y1, x2, y2 = info["box"]
    cv2.rectangle(bild, (x1, y1), (x2, y2), info["farbe"], info["dicke"])
    if info["gesicht"] is not None:
        gx, gy, gb, gh = info["gesicht"]
        cv2.rectangle(bild, (gx, gy), (gx + gb, gy + gh), info["farbe"], 1)
    text_mit_hintergrund(bild, info["label"], x1, y1, info["farbe"])


def legende_zeichnen(bild, kamera_fps, ki_fps, zeiten, zaehler, offen_pid):
    y = 24
    text_mit_hintergrund(bild, f"Kamera {kamera_fps:4.1f} FPS | KI {ki_fps:4.1f} FPS", 8, y, (40, 40, 40))
    y += 22
    text_mit_hintergrund(bild, f"YOLO {zeiten['yolo']:3.0f} ms ({zeiten.get('geraet', 'cpu')}) | Gesicht {zeiten['gesicht']:3.0f} ms",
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


class Messer:
    """Misst, wie oft pro Sekunde etwas passiert (gleitender Mittelwert)."""

    def __init__(self):
        self.wert, self.t = 0.0, time.time()

    def tick(self):
        jetzt = time.time()
        self.wert = 0.9 * self.wert + 0.1 * (1.0 / max(jetzt - self.t, 1e-6))
        self.t = jetzt


# ---------------------------------------------------------------------------
# Die KI: alles, was pro Bild gerechnet wird
# ---------------------------------------------------------------------------
def geraet_waehlen(modell, bildgroesse: int) -> str:
    """Sucht das schnellste Rechengerät für YOLO.

    Neuere Intel-Laptops (z. B. Core Ultra) haben neben der CPU eine starke
    Grafikeinheit (GPU) und eine NPU (KI-Beschleuniger). OpenVINO kann YOLO
    dort rechnen lassen. Dann bleibt die CPU frei für Kamera und Gesichter.
    Gibt es keine Intel-Grafik, wird automatisch die CPU genommen.
    """
    wunsch = str(E.GERAET or "cpu").lower()
    try:
        import openvino as ov
        verfuegbar = ov.Core().available_devices          # z. B. ['CPU', 'GPU', 'NPU']
    except Exception:
        return "cpu"
    print(f"  OpenVINO findet: {', '.join(verfuegbar)}")
    if wunsch == "cpu":
        return "cpu"
    if wunsch == "auto":
        if not any(d.startswith("GPU") for d in verfuegbar):
            print("  Keine Intel-Grafik gefunden, YOLO rechnet auf der CPU.")
            return "cpu"
        wunsch = "intel:gpu"
    leer = np.zeros((bildgroesse, bildgroesse, 3), dtype=np.uint8)
    try:
        modell.predict(leer, device=wunsch, imgsz=bildgroesse, verbose=False)
        print(f"  YOLO rechnet auf: {wunsch}")
        return wunsch
    except Exception as fehler:
        print(f"  {wunsch} geht nicht ({type(fehler).__name__}), YOLO rechnet auf der CPU.")
        return "cpu"


class KI:
    def __init__(self, modell, gesichter, referenzen, referenz_ordner, bildgroesse, protokoll):
        self.modell = modell
        self.gesichter = gesichter
        self.referenzen = referenzen
        self.referenz_ordner = referenz_ordner
        self.protokoll = protokoll
        self.personen: dict[int, Person] = {}
        self.offene: deque[int] = deque()
        self.zeiten = {"yolo": 0.0, "gesicht": 0.0, "geraet": "cpu"}
        self.track_args = dict(persist=True, classes=[E.PERSON_KLASSE], imgsz=bildgroesse,
                               conf=E.KONFIDENZ, tracker="bytetrack.yaml", verbose=False)
        self.geraet = geraet_waehlen(modell, bildgroesse)
        if self.geraet != "cpu":
            self.track_args["device"] = self.geraet
        self.zeiten["geraet"] = self.geraet
        self.letzte_gesichter = None
        self.gesicht_zaehler = 0
        self.befehle: deque = deque()   # Tasten aus der Anzeige (thread-sicher genug für append/popleft)
        self.ergebnis = {"rahmen": [], "zaehler": Counter(), "offen": None}
        self.messer = Messer()
        self.ton = Ton()

    # --- Befehle von der Tastatur (werden im KI-Thread ausgeführt) ----------
    def befehle_ausfuehren(self, bild):
        while self.befehle:
            befehl = self.befehle.popleft()
            if befehl[0] == "einlernen":
                rolle = befehl[1]
                pfad = referenz_speichern(bild, rolle, self.referenz_ordner)
                print(f"Neues Referenzbild für {rolle}: {pfad}")
                print("Lade Referenzbilder neu ...")
                self.referenzen = Referenzen(self.referenz_ordner, self.modell, self.gesichter)
                self.personen.clear()      # alle Personen neu bewerten
                self.offene.clear()
            elif befehl[0] == "entscheid":
                pid, status = befehl[1], befehl[2]
                person = self.personen.get(pid)
                if person is not None and person.status == "offen":
                    person.status = status
                    self.protokoll.schreiben(pid, person, status)
                    if status == "bestaetigt":
                        self.ton.bestaetigt()
                    print(f"Person #{pid}: {status}")

    # --- ein Bild auswerten ---------------------------------------------------
    def verarbeiten(self, bild, bildnummer: int) -> dict:
        self.befehle_ausfuehren(bild)
        referenzen, gesichter = self.referenzen, self.gesichter

        # Personen finden und verfolgen
        t0 = time.perf_counter()
        ergebnis = self.modell.track(bild, **self.track_args)[0]
        self.zeiten["yolo"] = 0.8 * self.zeiten["yolo"] + 0.2 * (time.perf_counter() - t0) * 1000
        boxen = ergebnis.boxes.xyxy.cpu().numpy() if len(ergebnis.boxes) else []
        ids = (ergebnis.boxes.id.int().cpu().tolist()
               if len(ergebnis.boxes) and ergebnis.boxes.id is not None else [None] * len(boxen))

        # Gesichter finden und den Personen zuteilen
        t0 = time.perf_counter()
        # Gesichter nur jedes N. Bild suchen, dazwischen die letzten Positionen nehmen
        self.gesicht_zaehler += 1
        if self.letzte_gesichter is None or self.gesicht_zaehler % max(1, E.GESICHT_SUCHE_JEDES) == 0:
            self.letzte_gesichter = gesichter.finden(bild)
        alle_gesichter = self.letzte_gesichter
        zugeteilt, freie_gesichter = gesichter_zuteilen(alle_gesichter, boxen)

        rahmen, zaehler = [], Counter()
        vergleiche = 0   # Anzahl Gesichtsvergleiche in diesem Bild

        for i, (box, pid) in enumerate(zip(boxen, ids)):
            person = self.personen.setdefault(pid, Person()) if pid is not None else Person()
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

            # abstimmen
            alte_rolle = person.rolle
            person.abstimmen()
            if pid is not None and person.rolle != alte_rolle:
                self.protokoll.schreiben(pid, person, "erkannt")
            if person.rolle == "wanted" and person.status is None and pid is not None:
                person.status = "offen"
                self.offene.append(pid)
                self.ton.alarm()           # Sirene: neue WANTED-Person gesichtet

            rahmen.append(rahmen_info(box, pid, person, gesicht))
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
                self.ton.alarm()           # gilt auch für Gesichter ganz nah an der Kamera
            rahmen.append(rahmen_info(box, None, einzel, g))
            zaehler[einzel.rolle] += 1
        self.zeiten["gesicht"] = 0.8 * self.zeiten["gesicht"] + 0.2 * (time.perf_counter() - t0) * 1000

        # Offene Bestätigungen aufräumen
        while self.offene and (self.offene[0] not in self.personen
                               or self.personen[self.offene[0]].status != "offen"):
            self.offene.popleft()

        # Erinnerung, solange eine WANTED-Person noch nicht bestätigt ist
        if self.offene and E.TON_WIEDERHOLEN and time.time() - self.ton.letzter_alarm >= E.TON_WIEDERHOLEN:
            self.ton.alarm()

        self.messer.tick()
        self.ergebnis = {"rahmen": rahmen, "zaehler": zaehler,
                         "offen": self.offene[0] if self.offene else None}
        return self.ergebnis


def ki_thread(ki: KI, leser: KameraLeser, laeuft: threading.Event):
    """Die KI nimmt sich immer das neuste Kamerabild, egal wie viele sie verpasst."""
    nummer = 0
    while laeuft.is_set():
        bild, neue_nummer = leser.read(nummer)
        if bild is None:
            continue
        nummer = neue_nummer
        try:
            ki.verarbeiten(bild, nummer)
        except Exception as fehler:          # Fehler anzeigen statt still abzustürzen
            print(f"Fehler in der KI: {fehler}")
            time.sleep(0.5)


# ---------------------------------------------------------------------------
# Hauptprogramm (= Anzeige)
# ---------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(description="Drohnen-KI: Personenerkennung mit Rollen")
    p.add_argument("--quelle", default=E.QUELLE, help="Kameraindex (0, 1, ...) oder Videodatei")
    p.add_argument("--modell", default=E.MODELL)
    p.add_argument("--bildgroesse", type=int, default=E.BILDGROESSE)
    p.add_argument("--breite", type=int, default=E.BREITE, help="gewünschte Kamera-Auflösung")
    p.add_argument("--hoehe", type=int, default=E.HOEHE)
    p.add_argument("--kamera-fps", type=int, default=E.KAMERA_FPS, help="gewünschte Kamera-FPS, z. B. 60 (0 = Standard)")
    p.add_argument("--schnittstelle", default=E.SCHNITTSTELLE, choices=["auto", "dshow", "msmf"],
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

    cap, ist_kamera = quelle_oeffnen(args.quelle, args.breite, args.hoehe, args.schnittstelle, args.kamera_fps)
    protokoll = Protokoll(not args.kein_protokoll)
    ki = KI(modell, gesichter, referenzen, args.referenzen, args.bildgroesse, protokoll)

    # Kamera: Lese-Thread und KI-Thread starten.
    # Videodatei: kein Thread, jedes Bild wird nacheinander ausgewertet (für Tests und Aufnahmen).
    leser, laeuft = None, threading.Event()
    if ist_kamera:
        leser = KameraLeser(cap)
        laeuft.set()
        threading.Thread(target=ki_thread, args=(ki, leser, laeuft), daemon=True).start()

    anzeige_messer = Messer()
    schreiber = None
    nummer = 0
    if not args.ohne_fenster:
        cv2.namedWindow("Drohnen-KI", cv2.WINDOW_NORMAL)

    while True:
        # Neues Kamerabild holen (jedes, nicht nur die von der KI ausgewerteten)
        if leser:
            bild, nummer = leser.read(nummer)
            if bild is None:
                print("Die Kamera liefert keine Bilder.")
                break
            ergebnis = ki.ergebnis            # neuste Rahmen der KI (können ein paar Bilder alt sein)
        else:
            ok, bild = cap.read()
            if not ok:
                print("Keine Bilder mehr von der Quelle.")
                break
            nummer += 1
            ergebnis = ki.verarbeiten(bild, nummer)
        anzeige_messer.tick()

        anzeige = bild.copy()
        for info in ergebnis["rahmen"]:
            rahmen_zeichnen(anzeige, info)
        legende_zeichnen(anzeige, anzeige_messer.wert, ki.messer.wert, ki.zeiten,
                         ergebnis["zaehler"], ergebnis["offen"])

        if args.aufnahme:
            if schreiber is None:
                h, w = anzeige.shape[:2]
                quelle_fps = cap.get(cv2.CAP_PROP_FPS) or 25
                schreiber = cv2.VideoWriter(args.aufnahme, cv2.VideoWriter_fourcc(*"mp4v"), quelle_fps, (w, h))
            schreiber.write(anzeige)

        if args.ohne_fenster:
            continue

        # Tasten: werden als Befehl an die KI weitergegeben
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
            ki.befehle.append(("einlernen", "admin" if taste == ord("a") else "wanted"))
        if ergebnis["offen"] is not None and taste in (ord("b"), ord("v")):
            ki.befehle.append(("entscheid", ergebnis["offen"], "bestaetigt" if taste == ord("b") else "verworfen"))

    laeuft.clear()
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
