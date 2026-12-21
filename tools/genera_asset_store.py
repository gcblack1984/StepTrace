"""Crea le immagini del pacchetto MSIX (store/Assets) e i loghi della scheda dello Store dal logo di StepTrace.

Richiede Pillow. Avvio dalla cartella del progetto: python tools/genera_asset_store.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

RADICE = Path(__file__).resolve().parent.parent
ASSETS = RADICE / "store" / "Assets"
SCALE = (100, 125, 150, 200, 400)
SFONDO = (22, 25, 29, 255)          # #16191D, come lo splash


def icona(lato: int) -> Image.Image:
    """Logo di StepTrace (lo stesso dello splash e di assets/steptrace.ico), disegnato in grande e ridotto."""
    s = max(lato, 16) * 4
    k = s / 56
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, s - 1, s - 1], radius=int(12 * k), fill="#16191D", outline="#3A4048", width=max(1, int(k)))
    pts = [(12 * k, 40 * k), (22 * k, 28 * k), (32 * k, 33 * k), (44 * k, 16 * k)]
    d.line(pts, fill="#7FD1C7", width=int(4 * k), joint="curve")
    for x, y in pts[1:-1]:
        r = 2 * k
        d.ellipse([x - r, y - r, x + r, y + r], fill="#7FD1C7")
    d.ellipse([8 * k, 36 * k, 16 * k, 44 * k], fill="#7FD1C7")
    d.ellipse([39.5 * k, 11.5 * k, 48.5 * k, 20.5 * k], fill="#F59E0B")
    return img.resize((lato, lato), Image.LANCZOS)


def su_tela(larghezza, altezza, lato_icona, sfondo=(0, 0, 0, 0)):
    tela = Image.new("RGBA", (larghezza, altezza), sfondo)
    ic = icona(max(lato_icona, 16))
    tela.alpha_composite(ic, ((larghezza - ic.width) // 2, (altezza - ic.height) // 2))
    return tela


def main():
    ASSETS.mkdir(parents=True, exist_ok=True)
    for f in ASSETS.glob("*.png"):
        f.unlink()
    salva = lambda img, nome: img.save(ASSETS / nome)
    for s in SCALE:
        k = s / 100
        salva(icona(round(44 * k)), f"Square44x44Logo.scale-{s}.png")
        lato = round(150 * k)
        salva(su_tela(lato, lato, round(lato * 0.66)), f"Square150x150Logo.scale-{s}.png")
        lato = round(71 * k)
        salva(su_tela(lato, lato, round(lato * 0.7)), f"SmallTile.scale-{s}.png")
        lato = round(310 * k)
        salva(su_tela(lato, lato, round(lato * 0.55)), f"LargeTile.scale-{s}.png")
        w, h = round(310 * k), round(150 * k)
        salva(su_tela(w, h, round(h * 0.66)), f"Wide310x150Logo.scale-{s}.png")
        salva(icona(round(50 * k)), f"StoreLogo.scale-{s}.png")
        w, h = round(620 * k), round(300 * k)
        salva(su_tela(w, h, round(h * 0.6), SFONDO), f"SplashScreen.scale-{s}.png")
    for t in (16, 20, 24, 30, 32, 36, 40, 48, 60, 64, 72, 80, 96, 256):
        ic = icona(t)
        for suff in ("", "_altform-unplated", "_altform-lightunplated"):
            salva(ic, f"Square44x44Logo.targetsize-{t}{suff}.png")
    print(f"{len(list(ASSETS.glob('*.png')))} immagini in {ASSETS}")


if __name__ == "__main__":
    main()
