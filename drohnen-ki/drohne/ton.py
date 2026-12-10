"""Soundeffekte: Alarm, wenn eine WANTED-Person gesichtet wird, und ein kurzer Ton bei Bestätigung.

Die Töne sind WAV-Dateien im Ordner "toene". Fehlen sie, erzeugt das Programm
sie beim ersten Start selbst (eine Sirene und ein Doppel-Piep). Wer will, kann
die Dateien durch eigene WAV-Dateien mit gleichem Namen ersetzen.

Abgespielt wird mit "winsound", das in Python unter Windows schon eingebaut ist
(keine Installation nötig). Das Abspielen läuft im Hintergrund (SND_ASYNC),
damit Kamera und KI nicht warten müssen.
"""

import math
import struct
import time
import wave
from pathlib import Path

import einstellungen as E

try:
    import winsound
except ImportError:          # nicht Windows: dann ohne Ton
    winsound = None

RATE = 44100


def _wav_schreiben(pfad: Path, samples: list[float]):
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, s)) * 32000)) for s in samples))


def _sirene(dauer=1.6, tief=650.0, hoch=1350.0, wechsel=0.4) -> list[float]:
    """Tonhöhe fährt rauf und runter wie bei einer Sirene."""
    samples, phase = [], 0.0
    n = int(RATE * dauer)
    for i in range(n):
        t = i / RATE
        anteil = (t % wechsel) / wechsel
        dreieck = 2 * anteil if anteil < 0.5 else 2 * (1 - anteil)
        freq = tief + (hoch - tief) * dreieck
        phase += 2 * math.pi * freq / RATE
        huelle = min(1.0, i / 800, (n - i) / 800)   # weich ein- und ausblenden (kein Knacken)
        samples.append(0.6 * huelle * math.sin(phase))
    return samples


def _doppel_piep() -> list[float]:
    samples = []
    for freq in (880.0, 1320.0):
        n = int(RATE * 0.12)
        for i in range(n):
            huelle = min(1.0, i / 300, (n - i) / 300)
            samples.append(0.5 * huelle * math.sin(2 * math.pi * freq * i / RATE))
        samples.extend([0.0] * int(RATE * 0.05))
    return samples


class Ton:
    def __init__(self):
        self.aktiv = E.TON_AN and winsound is not None
        self.letzter_alarm = 0.0
        if not self.aktiv:
            if E.TON_AN:
                print("  Ton nur unter Windows verfügbar.")
            return
        ordner = Path(E.TON_ORDNER)
        ordner.mkdir(exist_ok=True)
        self.alarm_datei = ordner / "alarm.wav"
        self.ok_datei = ordner / "bestaetigt.wav"
        if not self.alarm_datei.exists():
            _wav_schreiben(self.alarm_datei, _sirene())
        if not self.ok_datei.exists():
            _wav_schreiben(self.ok_datei, _doppel_piep())

    def _spielen(self, datei: Path):
        try:
            winsound.PlaySound(str(datei), winsound.SND_FILENAME | winsound.SND_ASYNC)
        except RuntimeError as fehler:
            print(f"Ton konnte nicht abgespielt werden: {fehler}")

    def alarm(self):
        """Sirene, aber höchstens alle TON_PAUSE Sekunden (sonst dauernd Lärm)."""
        if not self.aktiv:
            return
        jetzt = time.time()
        if jetzt - self.letzter_alarm >= E.TON_PAUSE:
            self.letzter_alarm = jetzt
            self._spielen(self.alarm_datei)

    def bestaetigt(self):
        if self.aktiv:
            self._spielen(self.ok_datei)
