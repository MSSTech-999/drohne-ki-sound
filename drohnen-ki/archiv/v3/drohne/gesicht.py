"""Gesichtserkennung mit OpenCV (YuNet findet Gesichter, SFace vergleicht sie).

Warum diese Modelle?
- Beide sind in OpenCV eingebaut, es braucht keine zusätzliche Bibliothek.
- Sie sind klein und laufen auf der CPU eines Laptops schnell genug.

Wie der Vergleich funktioniert:
- SFace macht aus einem Gesicht einen "Merkmalsvektor" mit 128 Zahlen.
- Zwei Vektoren vom gleichen Menschen zeigen in eine ähnliche Richtung.
- Gemessen wird das mit der Kosinus-Ähnlichkeit: 1 = gleiche Richtung, 0 = nichts gemeinsam.
- Ab 0.363 gilt laut OpenCV "gleiche Person" (empfohlener Schwellwert von SFace).

Geschwindigkeit: Gesichter werden in einem verkleinerten Bild gesucht
(GESICHT_SUCH_BREITE) und die Koordinaten danach zurückgerechnet. Der
Vergleich (SFace) läuft aber auf dem Originalbild, damit er genau bleibt.
"""

from pathlib import Path

import cv2
import numpy as np

import einstellungen as E


class Gesichter:
    def __init__(self, ordner_modelle: str):
        basis = Path(ordner_modelle)
        detektor = basis / "face_detection_yunet_2023mar.onnx"
        erkenner = basis / "face_recognition_sface_2021dec.onnx"
        if not detektor.exists() or not erkenner.exists():
            raise FileNotFoundError(f"Gesichtsmodelle fehlen im Ordner '{basis}'.")
        self.detektor = cv2.FaceDetectorYN.create(str(detektor), "", (320, 320), E.GESICHT_KONFIDENZ)
        self.erkenner = cv2.FaceRecognizerSF.create(str(erkenner), "")
        self._groesse = None

    def finden(self, bild: np.ndarray) -> np.ndarray:
        """Alle Gesichter im Bild. Jede Zeile: x, y, b, h, 5 Punkte (Augen, Nase, Mund), Sicherheit."""
        h, w = bild.shape[:2]
        faktor = 1.0
        klein = bild
        if E.GESICHT_SUCH_BREITE and w > E.GESICHT_SUCH_BREITE:
            faktor = w / E.GESICHT_SUCH_BREITE
            klein = cv2.resize(bild, (E.GESICHT_SUCH_BREITE, int(h / faktor)))
        groesse = (klein.shape[1], klein.shape[0])
        if groesse != self._groesse:
            self.detektor.setInputSize(groesse)
            self._groesse = groesse
        _, gesichter = self.detektor.detect(klein)
        if gesichter is None:
            return np.empty((0, 15), dtype=np.float32)
        gesichter = gesichter.copy()
        gesichter[:, :14] *= faktor   # Koordinaten zurück auf Originalgrösse
        return gesichter

    def merkmal(self, bild: np.ndarray, gesicht: np.ndarray) -> np.ndarray:
        """Richtet das Gesicht gerade aus (anhand der Augen) und berechnet den Merkmalsvektor."""
        ausgerichtet = self.erkenner.alignCrop(bild, gesicht)
        return self.erkenner.feature(ausgerichtet).copy()

    def aehnlichkeit(self, a: np.ndarray, b: np.ndarray) -> float:
        return float(self.erkenner.match(a, b, cv2.FaceRecognizerSF_FR_COSINE))


def gesichter_zuteilen(gesichter: np.ndarray, boxen) -> tuple[dict[int, np.ndarray], list[np.ndarray]]:
    """Ordnet jedes Gesicht höchstens einer Person zu.

    Bedingung: Die Mitte des Gesichts liegt innerhalb der Personen-Box und im
    oberen Teil (Kopfbereich). Gesichter ohne passende Person kommen in die
    zweite Liste (z. B. wenn jemand sehr nahe an der Kamera ist und YOLO
    nur den Kopf sieht).
    """
    zugeteilt: dict[int, np.ndarray] = {}
    uebrig: list[np.ndarray] = []
    for g in sorted(gesichter, key=lambda g: -g[2]):   # grosse Gesichter zuerst
        mx, my = g[0] + g[2] / 2, g[1] + g[3] / 2
        gefunden = None
        for i, (x1, y1, x2, y2) in enumerate(boxen):
            if i in zugeteilt:
                continue
            if x1 <= mx <= x2 and y1 <= my <= y1 + (y2 - y1) * 0.5:
                gefunden = i
                break
        if gefunden is None:
            uebrig.append(g)
        else:
            zugeteilt[gefunden] = g
    return zugeteilt, uebrig
