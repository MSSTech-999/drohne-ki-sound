"""Referenzbilder laden und Personen einer Rolle zuordnen.

Zwei Wege:
1. Gesicht (genau, aber nur wenn das Gesicht gross genug im Bild ist).
2. Kleidung als Ersatz (Farbhistogramm von Ober- und Unterkörper), z. B. wenn
   die Person weit weg ist oder den Rücken zeigt.

Kleidung: Jede Person wird in Oberkörper und Unterkörper geteilt. Für beide Teile
zählen wir, wie oft welche Farbe vorkommt (Histogramm im HSV-Farbraum).
Zwei Personen mit gleicher Kleidung haben ähnliche Histogramme.
"""

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

import einstellungen as E

BILD_ENDUNGEN = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


@dataclass
class Signatur:
    oben: np.ndarray
    unten: np.ndarray


@dataclass
class Referenz:
    rolle: str
    name: str
    signatur: Signatur | None
    gesicht: np.ndarray | None = None   # Merkmalsvektor, falls ein Gesicht gefunden wurde


def _histogramm(bereich: np.ndarray) -> np.ndarray:
    """Farbhistogramm eines Bildausschnitts im HSV-Farbraum.

    HSV trennt Farbton (H), Sättigung (S) und Helligkeit (V). Dadurch ist der
    Vergleich weniger empfindlich auf Licht und Schatten als bei RGB.
    """
    hsv = cv2.cvtColor(bereich, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1, 2], None, [18, 8, 8], [0, 180, 0, 256, 0, 256])
    cv2.normalize(hist, hist)
    return hist


def signatur_berechnen(bild: np.ndarray, box) -> Signatur | None:
    """Erstellt die Kleider-Signatur einer Person innerhalb der Box (x1, y1, x2, y2)."""
    x1, y1, x2, y2 = (int(v) for v in box)
    h, w = bild.shape[:2]
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(w, x2), min(h, y2)
    bw, bh = x2 - x1, y2 - y1
    if bw < 8 or bh < 16:
        return None

    # Links und rechts je 20 % abschneiden: dort ist oft Hintergrund.
    rand = int(bw * 0.2)
    xa, xb = x1 + rand, x2 - rand
    # Kopf (oberste 15 %) und Füsse (unterste 5 %) weglassen.
    oben = bild[y1 + int(bh * 0.15): y1 + int(bh * 0.50), xa:xb]
    unten = bild[y1 + int(bh * 0.50): y1 + int(bh * 0.95), xa:xb]
    if oben.size == 0 or unten.size == 0:
        return None
    return Signatur(_histogramm(oben), _histogramm(unten))


def aehnlichkeit(a: Signatur, b: Signatur) -> float:
    """0 = völlig anders, 1 = gleich (Bhattacharyya-Abstand umgedreht)."""
    d_oben = cv2.compareHist(a.oben, b.oben, cv2.HISTCMP_BHATTACHARYYA)
    d_unten = cv2.compareHist(a.unten, b.unten, cv2.HISTCMP_BHATTACHARYYA)
    return float(1.0 - (d_oben + d_unten) / 2.0)


def bild_laden(pfad: Path) -> np.ndarray | None:
    """Wie cv2.imread, funktioniert aber auch mit Umlauten im Pfad (Windows)."""
    daten = np.fromfile(str(pfad), dtype=np.uint8)
    return cv2.imdecode(daten, cv2.IMREAD_COLOR)


class Referenzen:
    """Lädt die Referenzbilder aus personen/admin und personen/wanted."""

    def __init__(self, ordner: str, modell, gesichter=None):
        self.liste: list[Referenz] = []
        self.gesichter = gesichter
        basis = Path(ordner)
        for rolle in ("admin", "wanted"):
            rollen_ordner = basis / rolle
            if not rollen_ordner.is_dir():
                continue
            for datei in sorted(rollen_ordner.iterdir()):
                if datei.suffix.lower() not in BILD_ENDUNGEN:
                    continue
                bild = bild_laden(datei)
                if bild is None:
                    print(f"  [!] Konnte {datei.name} nicht lesen, übersprungen")
                    continue
                box = self._groesste_person(bild, modell)
                sig = signatur_berechnen(bild, box)
                merkmal = self._gesicht_merkmal(bild)
                if sig is None and merkmal is None:
                    print(f"  [!] Keine brauchbare Person in {datei.name}")
                    continue
                self.liste.append(Referenz(rolle, datei.stem, sig, merkmal))
                art = "Gesicht + Kleidung" if merkmal is not None else "nur Kleidung (kein Gesicht gefunden)"
                print(f"  {rolle:7s} <- {datei.name:30s} {art}")

    def _gesicht_merkmal(self, bild):
        """Merkmalsvektor des grössten Gesichts im Referenzbild (oder None)."""
        if self.gesichter is None:
            return None
        gefunden = self.gesichter.finden(bild)
        if len(gefunden) == 0:
            return None
        groesstes = gefunden[int(np.argmax(gefunden[:, 2]))]
        return self.gesichter.merkmal(bild, groesstes)

    def zuordnen_gesicht(self, merkmal) -> tuple[str, float, str]:
        """Wie zuordnen(), aber über das Gesicht. Gesicht ohne Treffer = citizen."""
        beste = ("citizen", 0.0, "")
        for ref in self.liste:
            if ref.gesicht is None:
                continue
            wert = self.gesichter.aehnlichkeit(merkmal, ref.gesicht)
            if wert > beste[1]:
                beste = (ref.rolle, wert, ref.name)
        if beste[1] >= E.GESICHT_SCHWELLE:
            return beste
        return ("citizen", beste[1], "")

    @property
    def hat_gesichter(self) -> bool:
        return any(r.gesicht is not None for r in self.liste)

    @staticmethod
    def _groesste_person(bild, modell):
        """Sucht im Referenzbild die grösste Person. Ohne Treffer: ganzes Bild."""
        ergebnis = modell(bild, classes=[E.PERSON_KLASSE], conf=0.3, verbose=False)[0]
        if len(ergebnis.boxes) == 0:
            h, w = bild.shape[:2]
            return (0, 0, w, h)
        boxen = ergebnis.boxes.xyxy.cpu().numpy()
        flaechen = (boxen[:, 2] - boxen[:, 0]) * (boxen[:, 3] - boxen[:, 1])
        return boxen[int(np.argmax(flaechen))]

    def zuordnen(self, sig: Signatur) -> tuple[str, float, str]:
        """Gibt (rolle, ähnlichkeit, referenzname) zurück. Ohne Treffer: citizen."""
        beste = ("citizen", 0.0, "")
        for ref in self.liste:
            if ref.signatur is None:
                continue
            wert = aehnlichkeit(sig, ref.signatur)
            if wert > beste[1]:
                beste = (ref.rolle, wert, ref.name)
        if beste[1] >= E.SCHWELLE:
            return beste
        return ("citizen", beste[1], "")
