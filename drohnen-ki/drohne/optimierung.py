"""Automatische Optimierung: findet auf jedem Computer die schnellsten Einstellungen.

Statt zu raten, MISST das Programm beim ersten Start:
1. Kamera: Welche Windows-Schnittstelle (DSHOW oder MSMF) und welches Bildformat
   (MJPG komprimiert oder YUY2 unkomprimiert) liefert die meisten Bilder pro Sekunde?
2. Rechengerät: Ist YOLO auf der Intel-Grafik (GPU), dem KI-Beschleuniger (NPU)
   oder der CPU am schnellsten?

Das Ergebnis wird in "optimierung.json" gespeichert, damit es beim nächsten Start
nicht wieder ein paar Sekunden dauert. Neu messen: Datei löschen oder
"python main.py --neu-messen" starten (z. B. auf einem anderen Computer oder
mit einer anderen Kamera).
"""

import json
import platform
import time
import warnings
from pathlib import Path

import cv2
import numpy as np

DATEI = Path("optimierung.json")


def _laden() -> dict:
    try:
        return json.loads(DATEI.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _speichern(daten: dict):
    try:
        DATEI.write_text(json.dumps(daten, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Kamera
# ---------------------------------------------------------------------------
SCHNITTSTELLEN = {"dshow": cv2.CAP_DSHOW, "msmf": cv2.CAP_MSMF}


def kamera_einstellen(cap, breite, hoehe, fps, mjpg: bool):
    """Reihenfolge ist wichtig: Format, Auflösung, FPS, Format nochmals."""
    code = cv2.VideoWriter_fourcc(*"MJPG")
    if mjpg:
        cap.set(cv2.CAP_PROP_FOURCC, code)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, breite)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, hoehe)
    if fps:
        cap.set(cv2.CAP_PROP_FPS, fps)
    if mjpg:
        cap.set(cv2.CAP_PROP_FOURCC, code)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)


def _kamera_messen(index, backend, breite, hoehe, fps, mjpg, sekunden=1.5):
    cap = cv2.VideoCapture(index, backend)
    if not cap.isOpened():
        return None
    try:
        kamera_einstellen(cap, breite, hoehe, fps, mjpg)
        for _ in range(8):                  # warmlaufen (Belichtung stellt sich ein)
            cap.read()
        n, bild, start = 0, None, time.time()
        while time.time() - start < sekunden:
            ok, b = cap.read()
            if ok:
                n, bild = n + 1, b
        dauer = time.time() - start
    finally:
        cap.release()
    if bild is None or bild.mean() < 5:    # kein oder schwarzes Bild
        return None
    return n / dauer


def kamera_waehlen(index: int, breite: int, hoehe: int, fps: int, neu: bool = False) -> dict:
    """Gibt {"schnittstelle": ..., "mjpg": ..., "fps": ...} zurück (gemessen oder gespeichert)."""
    if platform.system() != "Windows":
        return {"schnittstelle": "auto", "mjpg": False, "fps": 0.0}
    schluessel = f"kamera_{index}_{breite}x{hoehe}_{fps}"
    daten = _laden()
    if not neu and schluessel in daten:
        return daten[schluessel]

    print(f"  Messe Kamera {index} (einmalig, ca. 10 Sekunden) ...")
    beste = None
    for name, backend in SCHNITTSTELLEN.items():
        for mjpg in (True, False):
            wert = _kamera_messen(index, backend, breite, hoehe, fps, mjpg)
            text = "kein Bild" if wert is None else f"{wert:4.1f} FPS"
            print(f"    {name:5s} {'MJPG' if mjpg else 'YUY2'}: {text}")
            if wert is None:
                continue
            # Bei fast gleichen FPS lieber YUY2: MJPG muss die CPU erst entpacken.
            if beste is None or wert > beste["fps"] + 2 or (abs(wert - beste["fps"]) <= 2 and not mjpg and beste["mjpg"]):
                beste = {"schnittstelle": name, "mjpg": mjpg, "fps": round(wert, 1)}
    if beste is None:
        beste = {"schnittstelle": "dshow", "mjpg": False, "fps": 0.0}
        print("    Keine Kombination liefert ein Bild. Kamera-Sperre oder Windows-Datenschutz prüfen.")
    else:
        print(f"  Beste Kamera-Einstellung: {beste['schnittstelle']}, "
              f"{'MJPG' if beste['mjpg'] else 'YUY2'}, {beste['fps']} FPS")
        daten[schluessel] = beste
        _speichern(daten)
    return beste


# ---------------------------------------------------------------------------
# Rechengerät für YOLO
# ---------------------------------------------------------------------------
# Neuere Ultralytics-Versionen nennen die Intel-Grafik "xpu" und die NPU "npu",
# ältere "intel:gpu" und "intel:npu". Wir probieren beide Schreibweisen.
NAMEN = {"GPU": ["xpu", "intel:gpu"], "NPU": ["npu", "intel:npu"]}


def _yolo_messen(modell, geraet, imgsz, runden=15):
    bild = np.random.randint(0, 255, (imgsz, imgsz, 3), dtype=np.uint8)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for _ in range(3):                  # aufwärmen (erstes Mal ist immer langsam)
            modell.predict(bild, device=geraet, imgsz=imgsz, verbose=False)
        start = time.perf_counter()
        for _ in range(runden):
            modell.predict(bild, device=geraet, imgsz=imgsz, verbose=False)
    return (time.perf_counter() - start) / runden * 1000


def geraet_waehlen(modell, modell_name: str, imgsz: int, wunsch: str = "auto", neu: bool = False) -> str:
    """Misst YOLO auf allen Intel-Geräten und nimmt das schnellste."""
    wunsch = (wunsch or "cpu").lower()
    if wunsch != "auto":
        return wunsch
    try:
        import openvino as ov
        verfuegbar = ov.Core().available_devices          # z. B. ['CPU', 'GPU', 'NPU']
    except Exception:
        return "cpu"
    if "openvino" not in modell_name:
        return "cpu"

    schluessel = f"geraet_{modell_name}_{imgsz}_{'-'.join(verfuegbar)}"
    daten = _laden()
    if not neu and schluessel in daten:
        return daten[schluessel]["geraet"]

    print(f"  OpenVINO findet: {', '.join(verfuegbar)}. Messe YOLO (einmalig) ...")
    ergebnisse = {}
    try:
        ergebnisse["cpu"] = _yolo_messen(modell, "cpu", imgsz)
        print(f"    cpu: {ergebnisse['cpu']:5.1f} ms")
    except Exception as fehler:
        print(f"    cpu: Fehler ({type(fehler).__name__})")
    for typ in ("GPU", "NPU"):
        if not any(d.startswith(typ) for d in verfuegbar):
            continue
        for name in NAMEN[typ]:
            try:
                ergebnisse[name] = _yolo_messen(modell, name, imgsz)
                print(f"    {name}: {ergebnisse[name]:5.1f} ms")
                break                       # diese Schreibweise geht, die andere nicht mehr probieren
            except Exception:
                continue
    if not ergebnisse:
        return "cpu"
    beste = min(ergebnisse, key=ergebnisse.get)
    print(f"  YOLO rechnet auf: {beste} ({ergebnisse[beste]:.1f} ms pro Bild)")
    daten[schluessel] = {"geraet": beste, "ms": {k: round(v, 1) for k, v in ergebnisse.items()}}
    _speichern(daten)
    return beste
