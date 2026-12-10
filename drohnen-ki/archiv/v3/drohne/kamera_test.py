"""Findet heraus, welche Kamera mit welcher Windows-Schnittstelle ein Bild liefert.

Probiert Kamera 0 bis 3 mit zwei Schnittstellen:
- DSHOW (DirectShow, alt, gut für Capture-Karten)
- MSMF  (Media Foundation, neu, oft besser für eingebaute Laptop-Kameras)

Für jede Kombination: Bild da? Wie hell (0 = schwarz)? Wie schnell?
"""
import time
import cv2

SCHNITTSTELLEN = {"DSHOW": cv2.CAP_DSHOW, "MSMF": cv2.CAP_MSMF}

print("Teste Kameras ... (dauert ca. 30 Sekunden)\n")
gut = []
for name, backend in SCHNITTSTELLEN.items():
    for index in range(4):
        cap = cv2.VideoCapture(index, backend)
        if not cap.isOpened():
            print(f"Kamera {index} {name:5s}: nicht vorhanden")
            continue
        for _ in range(5):          # erste Bilder sind oft dunkel, verwerfen
            cap.read()
        t = time.time()
        ok, bild, n = False, None, 0
        for _ in range(10):
            ok, b = cap.read()
            if ok:
                bild, n = b, n + 1
        dauer = time.time() - t
        cap.release()
        if bild is None:
            print(f"Kamera {index} {name:5s}: offen, aber keine Bilder")
            continue
        hell = bild.mean()
        fps = n / dauer if dauer > 0 else 0
        h, w = bild.shape[:2]
        status = "SCHWARZ" if hell < 5 else "OK"
        print(f"Kamera {index} {name:5s}: {w}x{h}, Helligkeit {hell:5.1f}, {fps:4.1f} FPS  -> {status}")
        if status == "OK":
            gut.append((index, name))
            cv2.imwrite(f"kamera_{index}_{name}.jpg", bild)

print()
if gut:
    print("Funktioniert:", ", ".join(f"Kamera {i} mit {n}" for i, n in gut))
    i, n = gut[0]
    print(f"\nIn start.bat eintragen:  python main.py --quelle {i} --schnittstelle {n.lower()}")
else:
    print("Keine Kamera liefert ein Bild. Siehe Hinweise in README (Abschnitt Kamera schwarz).")
input("\nEnter zum Beenden ...")
