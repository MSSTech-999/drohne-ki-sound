"""Gesichtserkennung mit OpenCV (YuNet findet Gesichter, SFace vergleicht sie).

Warum diese Modelle?
- Beide sind in OpenCV eingebaut, es braucht keine zusätzliche Bibliothek.
- Sie sind klein und laufen auf der CPU eines Laptops schnell genug.

Wie der Vergleich funktioniert:
- SFace macht aus einem Gesicht einen "Merkmalsvektor" mit 128 Zahlen.
- Zwei Vektoren vom gleichen Menschen zeigen in eine ähnliche Richtung.
- Gemessen wird das mit der Kosinus-Ähnlichkeit: 1 = gleiche Richtung, 0 = nichts gemeinsam.
- Ab 0.363 gilt laut OpenCV "gleiche Person" (empfohlener Schwellwert von SFace).

Grenze: Das Gesicht muss gross genug sein (siehe MIN_GESICHT_PX).
Aus der Luft ist es das meist nicht, dann übernimmt die Kleider-Erkennung.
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

    def finden(self, bild: np.ndarray) -> np.ndarray:
        """Alle Gesichter im Bild. Jede Zeile: x, y, b, h, 5 Punkte (Augen, Nase, Mund), Sicherheit."""
        h, w = bild.shape[:2]
        self.detektor.setInputSize((w, h))
        _, gesichter = self.detektor.detect(bild)
        return gesichter if gesichter is not None else np.empty((0, 15), dtype=np.float32)

    def merkmal(self, bild: np.ndarray, gesicht: np.ndarray) -> np.ndarray:
        """Richtet das Gesicht gerade aus (anhand der Augen) und berechnet den Merkmalsvektor."""
        ausgerichtet = self.erkenner.alignCrop(bild, gesicht)
        return self.erkenner.feature(ausgerichtet).copy()

    def aehnlichkeit(self, a: np.ndarray, b: np.ndarray) -> float:
        return float(self.erkenner.match(a, b, cv2.FaceRecognizerSF_FR_COSINE))


def gesicht_zu_person(gesichter: np.ndarray, box) -> np.ndarray | None:
    """Sucht das Gesicht, das zu einer Personen-Box gehört.

    Bedingung: Die Mitte des Gesichts liegt innerhalb der Box und im oberen
    Teil (Kopfbereich). Bei mehreren Kandidaten nehmen wir das grösste.
    """
    x1, y1, x2, y2 = box
    kopf_unten = y1 + (y2 - y1) * 0.45
    bestes, groesse = None, 0.0
    for g in gesichter:
        mx, my = g[0] + g[2] / 2, g[1] + g[3] / 2
        if x1 <= mx <= x2 and y1 <= my <= kopf_unten and g[2] > groesse:
            bestes, groesse = g, g[2]
    return bestes
