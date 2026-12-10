"""Misst, wie viele Bilder pro Sekunde die Kamera WIRKLICH liefert (ohne KI).

Probiert für Kamera 0 bis 2 beide Windows-Schnittstellen (DSHOW, MSMF),
jeweils mit und ohne MJPG, bei 1280x720. So sieht man, welche Kombination
die meisten FPS bringt. Die KI läuft dabei nicht, es ist ein reiner Kameratest.
"""
import time
import cv2

SCHNITTSTELLEN = {"dshow": cv2.CAP_DSHOW, "msmf": cv2.CAP_MSMF}
MJPG = cv2.VideoWriter_fourcc(*"MJPG")


def format_name(cap):
    f = int(cap.get(cv2.CAP_PROP_FOURCC))
    return "".join(chr((f >> 8 * i) & 0xFF) for i in range(4)).strip() or "?"


def messen(index, backend, mit_mjpg, breite=1280, hoehe=720, fps=30):
    cap = cv2.VideoCapture(index, backend)
    if not cap.isOpened():
        return None
    if mit_mjpg:
        cap.set(cv2.CAP_PROP_FOURCC, MJPG)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, breite)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, hoehe)
    cap.set(cv2.CAP_PROP_FPS, fps)
    if mit_mjpg:
        cap.set(cv2.CAP_PROP_FOURCC, MJPG)
    for _ in range(10):                 # Kamera warmlaufen lassen (Belichtung)
        cap.read()
    n, bild, t = 0, None, time.time()
    while time.time() - t < 3:          # 3 Sekunden lang zählen
        ok, b = cap.read()
        if ok:
            n, bild = n + 1, b
    dauer = time.time() - t
    info = (format_name(cap), int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    cap.release()
    if bild is None:
        return ("keine Bilder", 0, 0, 0)
    return (info[0], info[1], info[2], n / dauer, bild.mean())


print("Messe Kameras ... (pro Kombination 3 Sekunden)\n")
beste = None
for index in range(3):
    for name, backend in SCHNITTSTELLEN.items():
        for mit_mjpg in (True, False):
            r = messen(index, backend, mit_mjpg)
            if r is None:
                continue
            if r[0] == "keine Bilder":
                print(f"Kamera {index} {name:5s} MJPG={'ja ' if mit_mjpg else 'nein'}: offen, aber keine Bilder")
                continue
            fmt, w, h, fps, hell = r
            warnung = "  (sehr dunkel, Kamera-Sperre?)" if hell < 5 else ""
            print(f"Kamera {index} {name:5s} MJPG={'ja ' if mit_mjpg else 'nein'}: {w}x{h} {fmt:4s} "
                  f"-> {fps:5.1f} FPS, Helligkeit {hell:5.1f}{warnung}")
            if hell >= 5 and (beste is None or fps > beste[0]):
                beste = (fps, index, name, mit_mjpg)

print()
if beste:
    fps, index, name, mit_mjpg = beste
    print(f"Am schnellsten: Kamera {index}, Schnittstelle {name}, MJPG {'an' if mit_mjpg else 'aus'} ({fps:.0f} FPS)")
    print("In einstellungen.py eintragen:")
    print(f'  QUELLE = "{index}"\n  SCHNITTSTELLE = "{name}"\n  KAMERA_MJPG = {mit_mjpg}')
    if fps < 20:
        print("\nImmer noch unter 20 FPS: mehr Licht! Im Dunkeln belichten Webcams länger und werden langsamer.")
else:
    print("Keine Kamera liefert ein Bild. Kamera-Sperre, Windows-Datenschutz oder andere App prüfen.")
input("\nEnter zum Beenden ...")
