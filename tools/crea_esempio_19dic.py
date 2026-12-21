"""Crea esempi/Esempio 19 dicembre.steptrace: una storia di prova completa su mappa.

19/12/2026, dalle 08:00 alle 13:00, a Brindisi. Le strade sono vere: i percorsi a piedi e in auto
vengono dal calcolo percorsi di OpenStreetMap (routing.openstreetmap.de, dati (c) OpenStreetMap
contributors, ODbL) e sono salvati in tools/percorsi_19dic.txt. Persone, negozi e fatti sono inventati.

- Soggetto B esce di casa a piedi; un edicolante lo nota.
- Soggetto A esce di casa, sale in auto (aggancio) e guida fino a piazza Crispi, vicino a B.
  L'auto ha un tracciato GPS e passa davanti a un varco di lettura targhe.
- A parcheggia, raggiunge B a piedi e camminano insieme: telecamera di un negozio, farmacia,
  cella telefonica, sosta al bar.
- B arriva in uno studio e si ferma lì; A torna da solo all'auto, rientra a casa passando davanti
  a una telecamera al semaforo e scende.

I file allegati sono generati qui: fotogrammi con testo, audio di prova, brevi video di prova.
Uso: python tools/crea_esempio_19dic.py
"""
import math
import shutil
import subprocess
import sys
import tempfile
import wave
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from steptrace.model import (LINK_HOOK, LINK_UNHOOK, SEG_DRAWN, SEG_GPS, SEG_JUMP, Annotation,  # noqa: E402
                             Background, Marker, Orientation, Pawn, Position, Segment, Step, Story)
from steptrace.storage import StoryDocument  # noqa: E402

DAY = datetime(2026, 12, 19)
R_EARTH = 6371000.0


def T(hhmm):
    h, m = hhmm.split(":")
    return (DAY + timedelta(hours=int(h), minutes=int(m))).isoformat()


def load_routes():
    """Percorsi reali: una riga per tratto, coordinate in centomillesimi di grado a differenze."""
    routes = {}
    for line in (Path(__file__).with_name("percorsi_19dic.txt")).read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        key, _dist, _names, data = line.split(";")
        lat = lng = 0
        pts = []
        for pair in data.split(","):
            a, b = map(int, pair.split())
            lat += a
            lng += b
            pts.append((lat / 1e5, lng / 1e5))
        routes[key] = pts
    return routes


ROUTES = load_routes()


def dist_m(a, b):
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_EARTH * math.asin(math.sqrt(h))


def bearing(a, b):
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dl = math.radians(b[1] - a[1])
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def move(p, deg, metres):
    """Punto a una certa distanza e direzione (0 = nord, senso orario)."""
    r = math.radians(deg)
    dlat = metres * math.cos(r) / 111320
    dlng = metres * math.sin(r) / (111320 * math.cos(math.radians(p[0])))
    return p[0] + dlat, p[1] + dlng


def P(p):
    return Position(lat=round(p[0], 6), lng=round(p[1], 6))


def inner(key):
    """Punti intermedi di un tratto (gli estremi sono le posizioni degli step)."""
    return [[round(a, 6), round(b, 6)] for a, b in ROUTES[key][1:-1]]


def drawn(key):
    return Segment(SEG_DRAWN, inner(key))


# luoghi: estremi dei percorsi reali
CASA_B = ROUTES["foot_casaB_edicola"][0]          # via Remo
EDICOLA = ROUTES["foot_casaB_edicola"][-1]        # via Imperatore Costantino
INCONTRO = ROUTES["foot_edicola_incontro"][-1]    # corte Passante
PARCHEGGIO = ROUTES["car_casaA_crispi"][-1]       # piazza Francesco Crispi
AUTO_A = ROUTES["car_casaA_crispi"][0]            # auto sotto casa di A
NEGOZIO = ROUTES["foot_incontro_negozio"][-1]     # via Piertommaso Santabarbara
FARMACIA = ROUTES["foot_negozio_farmacia"][-1]    # via Tommaso Rischinieri
CELLA = ROUTES["foot_farmacia_cella"][-1]         # largo Sciabiche
BAR = ROUTES["foot_cella_bar"][-1]                # via Cittadella Nuova
UFFICIO = ROUTES["foot_bar_ufficio"][-1]          # via 20 Settembre 1870


def side_point(route, target, metres, side=1):
    """Punto a lato della strada vicino a target, con la direzione che guarda la strada."""
    i = min(range(len(route)), key=lambda k: dist_m(route[k], target))
    j = min(i + 1, len(route) - 1)
    k = max(j - 1, 0)
    road = bearing(route[k], route[j]) if j != k else 0.0
    pos = move(route[i], road + 90 * side, metres)
    return pos, round(bearing(pos, route[i]))


# ------------------------------------------------------------------ file di prova
def font(size):
    for name in ("DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def photo(path: Path, title: str, subtitle: str, color="#2E3A46"):
    img = Image.new("RGB", (1280, 720), color)
    d = ImageDraw.Draw(img)
    for i in range(0, 1280, 80):                       # finto sfondo di strada
        d.line([(i, 720), (640, 360)], fill="#3D4B59", width=2)
    d.rectangle([30, 30, 1250, 690], outline="#C9CDD2", width=3)
    d.text((60, 60), title, fill="#FFFFFF", font=font(54))
    d.text((60, 140), subtitle, fill="#C9CDD2", font=font(30))
    d.text((60, 640), "IMMAGINE DI PROVA - StepTrace", fill="#F59E0B", font=font(26))
    img.save(path, quality=85)


def audio(path: Path, seconds=4, tone=440):
    rate = 16000
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = bytearray()
        for i in range(rate * seconds):
            env = 0.5 + 0.5 * math.sin(i / rate * 2 * math.pi * 1.5)      # voce simulata a sillabe
            v = int(6000 * env * math.sin(2 * math.pi * tone * i / rate))
            frames += v.to_bytes(2, "little", signed=True)
        w.writeframes(bytes(frames))


def video(path: Path, label: str, seconds=6):
    """Video H.264 di prova con orologio in sovraimpressione; se ffmpeg manca usa una foto al suo posto."""
    if not shutil.which("ffmpeg"):
        return False
    txt = label.replace(":", r"\:").replace("'", "")
    vf = (f"drawtext=text='{txt}':x=40:y=40:fontsize=40:fontcolor=white:box=1:boxcolor=black@0.5,"
          "drawtext=text='%{pts\\:hms}':x=40:y=h-80:fontsize=36:fontcolor=yellow:box=1:boxcolor=black@0.5")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=size=960x540:rate=25:duration={seconds}",
           "-f", "lavfi", "-i", f"sine=frequency=300:duration={seconds}", "-vf", vf,
           "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)]
    return subprocess.run(cmd).returncode == 0


# ------------------------------------------------------------------ tracciato GPS dell'auto
def gps_track(route, t_start, t_end, stops=(), every_s=15):
    """Punti GPS ogni every_s secondi lungo il percorso; stops = [(frazione del percorso, secondi fermo)]."""
    cum = [0.0]
    for a, b in zip(route, route[1:]):
        cum.append(cum[-1] + dist_m(a, b))
    total = cum[-1]
    span = (t_end - t_start).total_seconds()
    drive = span - sum(s for _, s in stops)

    def point_at(d):
        for i in range(1, len(cum)):
            if cum[i] >= d:
                seg = cum[i] - cum[i - 1]
                k = (d - cum[i - 1]) / seg if seg else 0.0
                a, b = route[i - 1], route[i]
                return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
        return route[-1]

    rows = []
    t = 0.0
    while t <= span + 0.1:
        moving = t
        for frac, secs in stops:
            stop_at = frac * drive
            if t > stop_at + secs:
                moving -= secs
            elif t > stop_at:
                moving = stop_at
        # partenza e arrivo più lenti, come in città
        x = max(0.0, min(1.0, moving / drive))
        x = x * x * (3 - 2 * x) * 0.35 + x * 0.65
        lat, lng = point_at(total * x)
        if 0 < t < span:                                  # errore del ricevitore, circa un metro
            lat, lng = move((lat, lng), (t * 37) % 360, 1.0)
        rows.append((t_start + timedelta(seconds=t), round(lat, 6), round(lng, 6)))
        t += every_s
    return rows


def main():
    tmp = Path(tempfile.mkdtemp())
    s = Story(title="Esempio: spostamenti 19 dicembre", start=T("08:00"), end=T("13:00"))
    s.pawns = [Pawn("a", "Soggetto A", "pedone"), Pawn("b", "Soggetto B", "pedone", color="#6D28D9"),
               Pawn("car", "Auto di A", "auto", gps_as_route=True)]
    doc = StoryDocument(s)

    def att(name, maker, *args, desc=""):
        p = tmp / name
        ok = maker(p, *args)
        if ok is False:                                  # niente ffmpeg: al posto del video una foto
            p = p.with_suffix(".jpg")
            photo(p, "Video non generato", args[0] if args else "")
        return doc.add_attachment(p, description=desc).id

    # tracciato GPS dell'auto: andata e ritorno su strade vere
    out_route, back_route = ROUTES["car_casaA_crispi"], ROUTES["car_crispi_casaA"]
    rows_out = gps_track(out_route, DAY.replace(hour=8, minute=20), DAY.replace(hour=8, minute=30), stops=[(0.5, 60)])
    rows_back = gps_track(back_route, DAY.replace(hour=11, minute=5), DAY.replace(hour=11, minute=17), stops=[(0.4, 50)])
    rows = rows_out + rows_back
    csv = tmp / "auto_di_A_gps.csv"
    csv.write_text("time,lat,lon\n" + "\n".join(f"{t:%Y-%m-%d %H:%M:%S},{a},{b}" for t, a, b in rows), encoding="utf-8")
    s.pawns[2].gps_attachment_id = doc.add_attachment(csv, description="Tracciato GPS dell'auto di A").id

    def gps_at(hhmm):
        t = datetime.fromisoformat(T(hhmm))
        best = min(rows, key=lambda r: abs((r[0] - t).total_seconds()))
        return best[1], best[2]

    # telecamere a lato della strada, puntate sul punto dove passa l'auto
    targhe_pos, targhe_dir = side_point(out_route, gps_at("08:24"), 12)
    semaforo_pos, semaforo_dir = side_point(back_route, gps_at("11:11"), 10, side=-1)
    negozio_pos, negozio_dir = side_point(ROUTES["foot_incontro_negozio"], NEGOZIO, 9)
    antenna = move(CELLA, 200, 380)                       # stazione radio a sud-ovest del largo
    antenna_dir = round(bearing(antenna, CELLA))
    casa_a = move(AUTO_A, 300, 28)                        # portone di A, a due passi dall'auto

    # file dei segnaposti
    targhe_f = att("targhe_082400.jpg", photo, "Lettura targhe 08:24:10", "Varco comunale, corsia verso il centro",
                   desc="Fotogramma del varco con la targa dell'auto")
    edicola_a = att("testimone_edicola.wav", audio, 4, 420, desc="Dichiarazione dell'edicolante")
    edicola_f = att("verbale_edicolante.jpg", photo, "Verbale di sommarie informazioni", "Pagina 1 di 2",
                    "#4B4F55", desc="Prima pagina del verbale")
    negozio_v = att("negozio_084600.mp4", video, "Negozio via Santabarbara 08:46", desc="Ripresa della telecamera del negozio")
    negozio_f1 = att("negozio_fotogramma_1.jpg", photo, "Negozio 08:46:12", "A e B passano davanti alla vetrina",
                     desc="I due soggetti insieme")
    negozio_f2 = att("negozio_fotogramma_2.jpg", photo, "Negozio 08:46:31", "Ingrandimento sul volto di A",
                     desc="Particolare")
    farmacia_f = att("farmacia.jpg", photo, "Farmacia", "Scontrino delle 08:55", "#2F4A3A",
                     desc="Scontrino di un acquisto pagato da B")
    cella_a = att("telefonata_0908.wav", audio, 5, 350, desc="Chiamata in uscita dal telefono di A")
    cella_f = att("scheda_cella.jpg", photo, "Cella BR-0815 settore 2", f"Azimut {antenna_dir} gradi", "#3A3550",
                  desc="Dati della cella forniti dal gestore")
    bar_f = att("bar_scontrino.jpg", photo, "Bar", "Scontrino delle 09:41, due caffè", "#4A3A2F",
                desc="Scontrino del bar")
    ufficio_f = att("ufficio_ingresso.jpg", photo, "Ingresso dello studio", "B entra alle 10:26", "#2F3F4A",
                    desc="Foto dell'ingresso dello studio")
    semaforo_v = att("semaforo_111100.mp4", video, "Telecamera semaforo 11:11", desc="Passaggio dell'auto al semaforo")
    semaforo_f = att("semaforo_fotogramma.jpg", photo, "Semaforo 11:11:40", "L'auto di A riparte con il verde",
                     desc="Fotogramma")

    st = []
    add = lambda *a, **k: st.append(Step(f"s{len(st) + 1:02d}", *a, **k))
    stay = lambda: Segment(SEG_DRAWN)

    # --- Soggetto B: da casa all'incontro
    add("b", T("08:00"), P(CASA_B), "B è in casa, in via Remo.", segment=stay())
    add("b", T("08:14"), P(CASA_B), "B esce di casa a piedi.", segment=drawn("foot_casaB_edicola"))
    add("b", T("08:22"), P(EDICOLA), "Un edicolante vede passare B.",
        marker=Marker("testimone", [edicola_a, edicola_f], "Edicola di via Imperatore Costantino. Il titolare "
                      "riconosce B e ricorda che camminava guardando il telefono."),
        segment=drawn("foot_edicola_incontro"))
    add("b", T("08:36"), P(INCONTRO), "B arriva in corte Passante e aspetta.", segment=stay())
    # --- Soggetto A: in casa, poi in auto
    add("a", T("08:00"), P(casa_a), "A è in casa, in via Solferino.", segment=stay())
    add("a", T("08:19"), P(casa_a), "A esce di casa.", segment=Segment(SEG_DRAWN))
    add("a", T("08:20"), P(AUTO_A), "A esce di casa e sale in auto.", LINK_HOOK, "car")
    add("car", T("08:20"), P(AUTO_A), "L'auto parte.", segment=Segment(SEG_GPS))
    add("car", T("08:24"), P(gps_at("08:24")), "L'auto passa dal varco di lettura targhe.",
        marker=Marker("telecamera", [targhe_f], "Varco di lettura targhe del Comune. Lettura alle 08:24:10.",
                      P(targhe_pos), Orientation(targhe_dir, 40, 60)), segment=Segment(SEG_GPS))
    add("car", T("08:30"), P(PARCHEGGIO), "Auto parcheggiata in piazza Crispi.", segment=stay())
    add("a", T("08:30"), P(PARCHEGGIO), "A parcheggia e scende.", LINK_UNHOOK, segment=drawn("foot_crispi_incontro"))
    # --- insieme
    together = [
        ("08:39", INCONTRO, "A raggiunge B in corte Passante.", None, "foot_incontro_negozio"),
        ("08:46", NEGOZIO, "Passano davanti al negozio di via Santabarbara.", "negozio", "foot_negozio_farmacia"),
        ("08:52", FARMACIA, "Entrano in farmacia.", "farmacia", None),
        ("09:00", FARMACIA, "Escono dalla farmacia.", None, "foot_farmacia_cella"),
        ("09:08", CELLA, "In largo Sciabiche A telefona.", "cella", "foot_cella_bar"),
        ("09:16", BAR, "Entrano al bar.", "bar", None),
        ("10:20", BAR, "Escono dal bar.", None, "foot_bar_ufficio"),
    ]
    for hhmm, pos, note, mk, leg in together:
        for who in ("a", "b"):
            marker = None
            if who == "a" and mk == "negozio":
                marker = Marker("telecamera", [negozio_v, negozio_f1, negozio_f2],
                                "Telecamera privata del negozio di abbigliamento, inquadra il marciapiede.",
                                P(negozio_pos), Orientation(negozio_dir, 70, 40))
            if who == "b" and mk == "farmacia":
                marker = Marker("punto", [farmacia_f], "Farmacia di via Rischinieri: B paga con il bancomat alle 08:55.")
            if who == "a" and mk == "cella":
                marker = Marker("cella", [cella_a, cella_f], "Cella BR-0815, settore 2. Chiamata di 3 minuti.",
                                P(antenna), Orientation(antenna_dir, 90, 480))
            if who == "b" and mk == "bar":
                marker = Marker("punto", [bar_f], "Bar di via Cittadella Nuova: il cameriere ricorda due uomini "
                                "al tavolo esterno.")
            seg = drawn(leg) if leg else stay()
            add(who, T(hhmm), P(pos), note if who == "a" else "", marker=marker, segment=seg)
    # --- B si ferma nello studio
    add("b", T("10:26"), P(UFFICIO), "B entra nello studio e resta lì.",
        marker=Marker("punto", [ufficio_f], "Studio professionale di via 20 Settembre, primo piano. "
                      "B esce solo dopo le 13:00."), segment=stay())
    add("b", T("13:00"), P(UFFICIO), "Fine dell'osservazione su B.")
    # --- A torna all'auto e a casa
    add("a", T("10:26"), P(UFFICIO), "A accompagna B fino allo studio e aspetta fuori.", segment=stay())
    add("a", T("11:00"), P(UFFICIO), "A se ne va da solo.", segment=drawn("foot_ufficio_crispi"))
    add("a", T("11:05"), P(PARCHEGGIO), "A torna all'auto.", LINK_HOOK, "car")
    add("car", T("11:05"), P(PARCHEGGIO), "L'auto riparte.", segment=Segment(SEG_GPS))
    add("car", T("11:11"), P(gps_at("11:11")), "Passaggio al semaforo.",
        marker=Marker("telecamera", [semaforo_v, semaforo_f], "Telecamera del semaforo sul percorso di ritorno.",
                      P(semaforo_pos), Orientation(semaforo_dir, 60, 60)), segment=Segment(SEG_GPS))
    add("car", T("11:17"), P(AUTO_A), "Auto parcheggiata sotto casa.")
    add("a", T("11:17"), P(AUTO_A), "A scende dall'auto.", LINK_UNHOOK, segment=Segment(SEG_DRAWN))
    add("a", T("11:18"), P(casa_a), "A rientra in casa.", segment=stay())
    add("a", T("13:00"), P(casa_a), "Fine dell'osservazione su A.")
    s.steps = st

    # sfondo e annotazioni
    allp = [p for r in ROUTES.values() for p in r] + [antenna]
    lat = [p[0] for p in allp]
    lng = [p[1] for p in allp]
    s.background = Background(bounds=[[min(lat) - 0.001, min(lng) - 0.001], [max(lat) + 0.001, max(lng) + 0.001]])
    ids = {(x.pawn_id, x.time): x.id for x in st}
    s.annotations = [
        Annotation("t1", "text", P(move(casa_a, 200, 70)), text="Abitazione di A", color="#1D4ED8", size=16),
        Annotation("t2", "text", P(move(CASA_B, 180, 40)), text="Abitazione di B", color="#6D28D9", size=16),
        Annotation("i1", "icon", P(move(PARCHEGGIO, 0, 25)), icon_id="parcheggio", color="#C2410C", size=26,
                   visibility="steps", step_ids=[ids[("car", T("08:30"))]]),
        Annotation("t3", "text", P(move(UFFICIO, 100, 70)), text="B resta qui", color="#B42318", size=18,
                   font="Arial Black", visibility="steps", step_ids=[ids[("b", T("10:26"))], ids[("b", T("13:00"))]]),
    ]

    out = doc.save(ROOT / "esempi" / "Esempio 19 dicembre.steptrace")
    problems = s.validate()
    doc.close()
    shutil.rmtree(tmp, ignore_errors=True)
    print("creato", out, "| step", len(st), "| punti GPS", len(rows), "| controlli:", problems or "nessun problema")


if __name__ == "__main__":
    main()
