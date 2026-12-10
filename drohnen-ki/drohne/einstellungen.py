"""Alle Einstellungen an einem Ort.

Die Werte sind Startwerte: mit euren eigenen Tests nachjustieren.
"""

# --- Kamera / Quelle ---------------------------------------------------------
# Diese Werte gelten, wenn man einfach "python main.py" startet.
QUELLE = "1"            # 0 = Laptop-Kamera, 1 = meist die Capture-Karte, oder Pfad zu einem Video
SCHNITTSTELLE = "auto"     # "auto" = beim ersten Start messen, was am schnellsten ist. Oder fest: "dshow", "msmf"
BREITE = 1280              # gewünschte Kamera-Auflösung
HOEHE = 720
KAMERA_FPS = 60             # gewünschte Kamera-FPS (0 = Standard der Kamera)
KAMERA_MJPG = "auto"       # "auto" = messen, ob MJPG (komprimiert) oder YUY2 schneller ist. Oder fest: True, False
KAMERA_BELICHTUNG = None   # None = automatisch. Bei zu wenig FPS im Dunkeln fest einstellen, z. B. -6 (kürzer = dunkler, aber schneller). Siehe README.

# --- Modell und Geschwindigkeit ---------------------------------------------
MODELL = "yolo11n.pt"      # kleinstes, schnellstes YOLO-Modell (wird beim ersten Start heruntergeladen)
OPENVINO = True            # Modell für Intel-Prozessoren umwandeln (2 bis 4 mal schneller). Braucht "pip install openvino".
GERAET = "auto"            # "auto" = YOLO auf CPU, Intel-Grafik und NPU messen und das schnellste nehmen. Oder fest: "cpu", "xpu", "npu"
BILDGROESSE = 640          # Eingangsgrösse für YOLO. Kleiner = schneller. Im Zimmer reicht 416 bis 480, draussen 640.
KONFIDENZ = 0.35           # Ab welcher Sicherheit YOLO etwas als Person meldet (0 bis 1).
PERSON_KLASSE = 0          # Im COCO-Datensatz ist Klasse 0 = "person".

# --- Rollen und Farben -------------------------------------------------------
# OpenCV arbeitet mit BGR (Blau, Grün, Rot), nicht mit RGB.
FARBEN = {
    "admin":   (0, 200, 0),     # grün
    "wanted":  (0, 0, 255),     # rot
    "citizen": (255, 140, 0),   # blau
}
NAMEN = {
    "admin": "ADMIN",
    "wanted": "WANTED",
    "citizen": "CITIZEN",
}

# --- Gesichtserkennung -------------------------------------------------------
NUR_GESICHT = True         # True = nur das Gesicht entscheidet. False = ohne Gesicht wird die Kleidung verglichen (draussen aus der Luft sinnvoll).
GESICHT_KONFIDENZ = 0.7    # Ab welcher Sicherheit YuNet etwas als Gesicht meldet.
GESICHT_SCHWELLE = 0.363   # Kosinus-Ähnlichkeit ab der zwei Gesichter als gleiche Person gelten (Empfehlung SFace).
MIN_GESICHT_PX = 24        # Kleinere Gesichter (Breite in Pixel) werden nicht verglichen.
GESICHT_SUCH_BREITE = 640  # Gesichter werden in einem verkleinerten Bild gesucht (schneller). 0 = volle Grösse.
GESICHT_SUCHE_JEDES = 2    # Gesichter nur in jedem 2. Bild suchen (dazwischen die letzten Positionen nehmen). 1 = jedes Bild.
GESICHT_INTERVALL = 4      # Gesicht einer bekannten Person nur jedes 4. Bild neu vergleichen (spart Rechenzeit).
GESICHT_MAX_PRO_BILD = 2   # Höchstens so viele Gesichtsvergleiche pro Bild (der Vergleich ist der langsamste Schritt).
GESICHT_GEWICHT = 3        # Ein Gesichts-Entscheid zählt so viel wie 3 Kleider-Entscheide.
MODELL_ORDNER = "modelle"  # Hier liegen die Gesichtsmodelle (YuNet und SFace).

# --- Zuordnung über Kleidung (nur wenn NUR_GESICHT = False) ------------------
SCHWELLE = 0.55            # Ab dieser Ähnlichkeit gilt eine Person als Treffer.
MIN_HOEHE_PX = 40          # Kleinere Personen werden nicht verglichen.

# --- Abstimmung gegen Flackern -----------------------------------------------
VERLAUF = 15               # Über so viele Entscheide wird pro Person abgestimmt.
MIN_STIMMEN = 0.6          # Anteil, der dieselbe Rolle zeigen muss.

# --- Ton --------------------------------------------------------------------
TON_AN = True              # Sirene, wenn eine WANTED-Person gesichtet wird
TON_PAUSE = 3              # Sekunden, bevor die Sirene wieder ertönen darf
TON_WIEDERHOLEN = 6        # Solange WANTED nicht bestätigt ist, alle 6 Sekunden erinnern (0 = nur einmal)
TON_ORDNER = "toene"       # eigene WAV-Dateien hier ablegen: alarm.wav, bestaetigt.wav

# --- Ordner ------------------------------------------------------------------
REFERENZ_ORDNER = "personen"
PROTOKOLL_ORDNER = "protokoll"
SCREENSHOT_ORDNER = "screenshots"
