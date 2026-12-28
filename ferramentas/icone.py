"""Gera onsafe/recursos/icone.ico e marca.png (capacete branco numa placa verde)."""
from pathlib import Path
from PIL import Image, ImageDraw

RAIZ = Path(__file__).resolve().parents[1]
REC = RAIZ / "onsafe" / "recursos"


def capacete(tam, fundo=True):
    s = 8
    W = tam * s
    im = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if fundo:
        d.rounded_rectangle((0, 0, W - 1, W - 1), radius=int(W * 0.2), fill=(0, 132, 61, 255))
        d.rounded_rectangle((int(W*.03), int(W*.03), W-1-int(W*.03), W-1-int(W*.03)), radius=int(W*.18),
                            outline=(255, 209, 0, 255), width=max(s, int(W*.035)))
    b = (255, 255, 255, 255)
    # cúpula
    d.pieslice((W*.2, W*.24, W*.8, W*.84), 180, 360, fill=b)
    # aba
    d.rounded_rectangle((W*.12, W*.52, W*.88, W*.63), radius=int(W*.04), fill=b)
    # crista
    d.rounded_rectangle((W*.45, W*.2, W*.55, W*.5), radius=int(W*.03), fill=(0, 132, 61, 255) if fundo else (0, 0, 0, 0))
    d.rounded_rectangle((W*.47, W*.24, W*.53, W*.5), radius=int(W*.02), fill=b)
    # faixa amarela embaixo
    d.rounded_rectangle((W*.3, W*.7, W*.7, W*.76), radius=int(W*.03), fill=(255, 209, 0, 255) if fundo else b)
    return im.resize((tam, tam), Image.LANCZOS)


if __name__ == "__main__":
    REC.mkdir(parents=True, exist_ok=True)
    capacete(256).save(REC / "icone.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    capacete(152, fundo=False).save(REC / "marca.png")
    capacete(256).save(REC / "icone.png")
    print("ok")
