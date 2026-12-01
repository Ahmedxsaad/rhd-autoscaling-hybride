"""Transforme une session de terminal réelle (enregistrée par `script --log-timing`) en vidéo MP4.

Les octets sont rejoués dans un émulateur de terminal (pyte) au rythme réel ; les silences de plus de
`--pause-max` secondes sont raccourcis (comme `idle_time_limit` d'asciinema). Un badge affiche le temps
réel écoulé : la compression du temps reste visible pour le spectateur.

Usage : python video/rendu_terminal.py sessions/x.tim sessions/x.out sortie.mp4 [--titre "..."]
"""
import argparse
import pathlib
import subprocess

import pyte
from PIL import Image, ImageDraw, ImageFont

L, H = 1920, 1080
COLS, ROWS = 118, 33
FPS = 15
POLICES = ["/usr/share/fonts/TTF/JetBrainsMonoNerdFontMono-Regular.ttf", "/usr/share/fonts/TTF/DejaVuSansMono.ttf"]
POLICES_GRAS = ["/usr/share/fonts/TTF/JetBrainsMonoNerdFontMono-Bold.ttf", "/usr/share/fonts/TTF/DejaVuSansMono-Bold.ttf"]
FOND = (22, 24, 30)
TEXTE = (220, 223, 228)
PALETTE = {
    "black": (40, 42, 54), "red": (237, 85, 101), "green": (80, 200, 120), "brown": (230, 180, 80),
    "blue": (90, 150, 240), "magenta": (200, 120, 220), "cyan": (80, 200, 210), "white": (220, 223, 228),
    "brightblack": (110, 115, 130), "brightred": (255, 110, 120), "brightgreen": (110, 230, 150),
    "brightbrown": (255, 210, 100), "brightyellow": (255, 210, 100), "brightblue": (120, 175, 255),
    "brightmagenta": (225, 150, 240), "brightcyan": (120, 225, 235), "brightwhite": (250, 250, 250),
}


def police(liste, taille):
    for p in liste:
        if pathlib.Path(p).exists():
            return ImageFont.truetype(p, taille)
    return ImageFont.load_default()


def couleur(c, defaut):
    if c == "default":
        return defaut
    if c in PALETTE:
        return PALETTE[c]
    if isinstance(c, str) and len(c) == 6:
        try:
            return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
        except ValueError:
            pass
    return defaut


def lire_session(tim, out):
    """Événements (délai, octets) d'un enregistrement `script --log-timing` (format avancé ou classique)."""
    donnees = pathlib.Path(out).read_bytes()
    # `script` écrit une ligne d'en-tête « Script started … » au début du fichier de sortie
    if donnees.startswith(b"Script started"):
        donnees = donnees[donnees.index(b"\n") + 1:]
    evts, pos = [], 0
    for ligne in pathlib.Path(tim).read_text().splitlines():
        champs = ligne.split()
        if not champs:
            continue
        if champs[0] in ("O", "I", "S", "H"):
            if champs[0] != "O":
                continue
            delai, n = float(champs[1]), int(champs[2])
        else:
            delai, n = float(champs[0]), int(champs[1])
        evts.append((delai, donnees[pos:pos + n]))
        pos += n
    return evts


def rendre(tim, out, sortie, titre="", pause_max=1.2, fin=2.0, acceleration=1.0):
    f, fg = police(POLICES, 25), police(POLICES_GRAS, 25)
    fb = police(POLICES_GRAS, 22)
    cw = f.getbbox("M")[2]
    lh = 29
    x0 = (L - COLS * cw) // 2
    y0 = 78
    ecran = pyte.Screen(COLS, ROWS)
    flux = pyte.ByteStream(ecran)

    ff = subprocess.Popen(["nice", "-n", "19", "ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo",
                           "-pix_fmt", "rgb24", "-s", f"{L}x{H}", "-r", str(FPS), "-i", "-",
                           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", sortie],
                          stdin=subprocess.PIPE)

    def image(t_reel):
        img = Image.new("RGB", (L, H), FOND)
        d = ImageDraw.Draw(img)
        # barre de fenêtre
        d.rectangle([0, 0, L, 52], fill=(34, 37, 46))
        for i, c in enumerate([(237, 85, 101), (255, 200, 80), (80, 200, 120)]):
            d.ellipse([24 + 30 * i, 17, 42 + 30 * i, 35], fill=c)
        d.text((140, 14), titre, font=fb, fill=(200, 205, 215))
        badge = f"temps réel {int(t_reel // 60):02d}:{int(t_reel % 60):02d}"
        if acceleration > 1:
            badge = f"accéléré ×{acceleration:g}    " + badge
        d.text((L - 40 - fb.getlength(badge), 14), badge, font=fb, fill=(150, 160, 175))
        for y in range(ROWS):
            ligne = ecran.buffer[y]
            for x in range(COLS):
                ch = ligne[x]
                if ch.data == " " and ch.bg == "default":
                    continue
                fgc, bgc = couleur(ch.fg, TEXTE), couleur(ch.bg, FOND)
                if ch.reverse:
                    fgc, bgc = bgc, fgc
                px, py = x0 + x * cw, y0 + y * lh
                if bgc != FOND:
                    d.rectangle([px, py, px + cw, py + lh], fill=bgc)
                if ch.data != " ":
                    d.text((px, py + 2), ch.data, font=fg if ch.bold else f, fill=fgc)
        # curseur
        if not ecran.cursor.hidden:
            px, py = x0 + ecran.cursor.x * cw, y0 + ecran.cursor.y * lh
            d.rectangle([px, py + 3, px + cw - 2, py + lh - 2], fill=(180, 185, 195))
        return img.tobytes()

    t_video, t_reel, prochaine = 0.0, 0.0, 0.0
    trame = image(0)
    for delai, octets in lire_session(tim, out):
        t_reel += delai
        attente = min(delai / acceleration, pause_max)
        # émettre les trames jusqu'à cet événement
        while prochaine + 1 / FPS <= t_video + attente:
            ff.stdin.write(trame)
            prochaine += 1 / FPS
        t_video += attente
        flux.feed(octets)
        trame = image(t_reel)
    for _ in range(int(fin * FPS)):
        ff.stdin.write(trame)
    ff.stdin.close()
    ff.wait()
    return t_video + fin


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("tim")
    ap.add_argument("out")
    ap.add_argument("sortie")
    ap.add_argument("--titre", default="")
    ap.add_argument("--pause-max", type=float, default=1.2)
    ap.add_argument("--acceleration", type=float, default=1.0)
    a = ap.parse_args()
    d = rendre(a.tim, a.out, a.sortie, a.titre, a.pause_max, acceleration=a.acceleration)
    print(f"{a.sortie} : {d:.1f} s")
