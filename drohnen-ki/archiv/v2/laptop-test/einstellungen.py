"""Alle Einstellungen an einem Ort.

Hier stellt ihr ein, wie streng die Zuordnung ist und welche Farben gelten.
Die Werte sind Startwerte: mit euren eigenen Testbildern nachjustieren.
"""

# --- Modell -----------------------------------------------------------------
# yolo11n.pt = kleinstes, schnellstes YOLO-Modell (wird beim ersten Start
# automatisch heruntergeladen). Für mehr Geschwindigkeit auf Intel-Laptops
# den OpenVINO-Export verwenden (siehe README).
MODELL = "yolo11n.pt"
BILDGROESSE = 640          # Eingangsgrösse fürs Modell. 960 findet kleinere Personen, ist aber langsamer.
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

# --- Zuordnung über Gesicht (zuerst) ------------------------------------------
# Ist ein Gesicht gross genug, entscheidet das Gesicht. Sonst die Kleidung.
GESICHT_KONFIDENZ = 0.8    # Ab welcher Sicherheit YuNet etwas als Gesicht meldet.
GESICHT_SCHWELLE = 0.363   # Kosinus-Ähnlichkeit ab der zwei Gesichter als gleiche Person gelten (Empfehlung SFace).
MIN_GESICHT_PX = 30        # Kleinere Gesichter (Breite in Pixel) werden nicht verglichen.
GESICHT_GEWICHT = 3        # Ein Gesichts-Entscheid zählt so viel wie 3 Kleider-Entscheide.
MODELL_ORDNER = "modelle"  # Hier liegen die Gesichtsmodelle (YuNet und SFace).

# --- Zuordnung über Kleidung (Ersatz) -------------------------------------------------
# Ähnlichkeit 0 = völlig anders, 1 = identisch.
SCHWELLE = 0.55            # Ab dieser Ähnlichkeit gilt eine Person als Treffer für eine Rolle.
MIN_HOEHE_PX = 40          # Personen, die im Bild kleiner sind, werden nicht verglichen (zu wenig Pixel).
VERLAUF = 15               # Über so viele Bilder wird pro Person abgestimmt, damit die Farbe nicht flackert.
MIN_STIMMEN = 0.6          # Anteil der Bilder, die dieselbe Rolle zeigen müssen.

# --- Ordner ------------------------------------------------------------------
REFERENZ_ORDNER = "personen"
PROTOKOLL_ORDNER = "protokoll"
SCREENSHOT_ORDNER = "screenshots"
