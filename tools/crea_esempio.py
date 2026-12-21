"""Crea esempi/Esempio 12 marzo.steptrace, la stessa storia del prototipo.

Contiene due pedine, aggancio e sgancio, segnaposti con più file, una telecamera e una cella
con orientamento e un tracciato GPS dell'auto. Le immagini sono segnaposto generati qui.
"""
import math
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from steptrace.model import (LINK_HOOK, LINK_UNHOOK, SEG_DRAWN, SEG_GPS, SEG_JUMP, Background, Marker,  # noqa: E402
                             Orientation, Pawn, Position, Segment, Step, Story)
from steptrace.storage import StoryDocument  # noqa: E402


def ll(x, y):
    """Coordinate del prototipo (960x440) in lat/lng attorno a un punto fittizio."""
    return round(40.6400 - y * 0.00002, 6), round(17.9250 + x * 0.00003, 6)


def P(x, y):
    a, b = ll(x, y)
    return Position(lat=a, lng=b)


def pts(*xy):
    return [list(ll(x, y)) for x, y in xy]


def fake_image(path: Path, text: str):
    img = Image.new("RGB", (960, 540), "#D9DED6")
    d = ImageDraw.Draw(img)
    d.rectangle([20, 20, 940, 520], outline="#5B6168", width=4)
    d.text((40, 40), text, fill="#16191D")
    img.save(path, quality=85)


def fake_audio(path: Path, seconds=2):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"".join(int(3000 * math.sin(i / 8)).to_bytes(2, "little", signed=True) for i in range(8000 * seconds)))


def main():
    day = "2026-03-12T"
    s = Story(title="Esempio: spostamenti 12 marzo", start=day + "08:00:00", end=day + "09:00:00",
              background=Background(bounds=[list(ll(0, 440)), list(ll(960, 0))]))
    s.pawns = [Pawn("a", "Soggetto A", "pedone"), Pawn("b", "Auto 1", "auto")]
    doc = StoryDocument(s)
    tmp = Path(tempfile.mkdtemp())

    def att(name, maker, *args, desc=""):
        p = tmp / name
        maker(p, *args)
        return doc.add_attachment(p, description=desc).id

    f1 = att("cam_bar_centrale.jpg", fake_image, "Telecamera bar 08:10", desc="Fotogramma della telecamera del bar")
    f2 = att("verbale_p1.jpg", fake_image, "Verbale, pagina 1", desc="Prima pagina del verbale")
    a1 = att("testimonianza_01.wav", fake_audio, desc="Dichiarazione del testimone")
    f3 = att("frame_083215.jpg", fake_image, "Piazza 08:32:15", desc="Il soggetto raggiunge l'auto")
    f4 = att("frame_083240.jpg", fake_image, "Piazza 08:32:40", desc="Il soggetto sale a bordo")
    a2 = att("telefonata_0840.wav", fake_audio, desc="Chiamata servita dalla cella")
    f5 = att("parcheggio.jpg", fake_image, "Parcheggio 08:55", desc="Parcheggio dove viene lasciata l'auto")

    # tracciato GPS dell'auto, un punto al minuto lungo il percorso del prototipo
    route = [(920, 400), (800, 400), (800, 300), (800, 210), (600, 210), (520, 240), (460, 210), (380, 210),
             (380, 90), (150, 90)]
    times = [5, 12, 20, 24, 29, 32, 34, 36, 40, 55]
    rows = ["time,lat,lon"]
    for m in range(5, 56):
        k = max(i for i, t in enumerate(times) if t <= m)
        if k == len(times) - 1:
            x, y = route[-1]
        else:
            f = (m - times[k]) / (times[k + 1] - times[k])
            x = route[k][0] + (route[k + 1][0] - route[k][0]) * f
            y = route[k][1] + (route[k + 1][1] - route[k][1]) * f
        la, lo = ll(x, y)
        rows.append(f"2026-03-12 08:{m:02d}:00,{la},{lo}")
    gps_file = tmp / "auto1_gps.csv"
    gps_file.write_text("\n".join(rows), encoding="utf-8")
    s.pawns[1].gps_attachment_id = doc.add_attachment(gps_file, description="Tracciato GPS Auto 1").id

    s.steps = [
        Step("s01", "a", day + "08:00:00", P(150, 420), "Il soggetto esce dall'abitazione.",
             segment=Segment(SEG_DRAWN, pts((150, 300)))),
        Step("s02", "b", day + "08:05:00", P(920, 400), "L'auto si mette in moto.", segment=Segment(SEG_GPS)),
        Step("s03", "a", day + "08:10:00", P(150, 210), "Ripreso dalla telecamera del bar.",
             marker=Marker("telecamera", [f1], "Telecamera del Bar Centrale, angolo via Roma.", P(210, 178),
                           Orientation(250, 70, 50)), segment=Segment(SEG_JUMP)),
        Step("s04", "b", day + "08:20:00", P(800, 300), "Un testimone nota l'auto ferma.",
             marker=Marker("testimone", [a1, f2], "Testimone T1, residente al civico 12."), segment=Segment(SEG_GPS)),
        Step("s05", "a", day + "08:25:00", P(380, 210), segment=Segment(SEG_DRAWN, pts((470, 210)))),
        Step("s06", "a", day + "08:32:00", P(520, 240), "Il soggetto sale a bordo dell'auto.", LINK_HOOK, "b",
             Marker("telecamera", [f3, f4], "Impianto comunale, telecamera 4 di 6.", P(562, 182),
                    Orientation(225, 60, 55))),
        Step("s07", "b", day + "08:32:00", P(520, 240), segment=Segment(SEG_GPS)),
        Step("s08", "b", day + "08:40:00", P(380, 90), "L'auto svolta verso nord.",
             marker=Marker("cella", [a2], "Cella BR-0423, settore ovest.", P(700, 48), Orientation(262, 110, 800)),
             segment=Segment(SEG_GPS)),
        Step("s09", "a", day + "08:55:00", P(150, 90), "Il soggetto scende e prosegue a piedi.", LINK_UNHOOK,
             segment=Segment(SEG_DRAWN, pts((200, 90)))),
        Step("s10", "b", day + "08:55:00", P(150, 90), marker=Marker("punto", [f5])),
        Step("s11", "a", day + "09:00:00", P(200, 40), "Ultimo punto noto."),
    ]
    out = doc.save(ROOT / "esempi" / "Esempio 12 marzo.steptrace")
    problems = s.validate()
    doc.close()
    print("creato", out, "| controlli:", problems or "nessun problema")


if __name__ == "__main__":
    main()
