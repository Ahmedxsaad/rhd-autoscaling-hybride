"""Assemble une vidéo à partir d'un scénario : segments visuels + narration synthétisée (piper, voix française).

Un scénario est un fichier YAML : une liste de segments, chacun avec un visuel et un texte lu.
  - {image: chemin.png, texte: "..."}                          image fixe (diapo, capture, figure)
  - {terminal: nom_session, titre: "...", texte: "..."}        session réelle enregistrée (video/sessions/nom.*)
  - {video: chemin.mp4, texte: "..."}                          clip déjà rendu
Le segment dure max(durée du visuel, durée de la narration + 0,8 s) : la dernière image est figée si besoin.

Usage : python video/assembler.py video/scenarios/pitch.yaml video/pitch.mp4
"""
import hashlib
import json
import pathlib
import re
import subprocess
import sys
import wave

import numpy as np
import yaml

ICI = pathlib.Path(__file__).resolve().parent
RACINE = ICI.parent
TRAVAIL = ICI / "travail"
VOIX = ICI / "voix" / "fr_FR-tom-medium.onnx"  # voix masculine, choisie par le groupe
PIPER = pathlib.Path.home() / ".local" / "bin" / "piper"
sys.path.insert(0, str(ICI))
import rendu_terminal  # noqa: E402


def duree(fichier):
    sortie = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(fichier)],
                            capture_output=True, text=True).stdout
    return float(json.loads(sortie)["format"]["duration"])


def ffmpeg(*args):
    subprocess.run(["nice", "-n", "19", "ffmpeg", "-y", "-loglevel", "error", *map(str, args)], check=True)


def phrases(texte):
    """Découpe la narration en phrases (la ponctuation reste attachée à la phrase)."""
    return [p for p in re.split(r"(?<=[.!?:;])\s+", " ".join(texte.split())) if p]


def narration(texte, vitesse=1.0):
    """Synthèse vocale phrase par phrase, pauses insérées ici, puis normalisation (mise en cache).

    On n'utilise pas --sentence-silence de piper : il insère un silence d'un nombre impair d'octets, ce qui
    décale d'un octet les échantillons 16 bits suivants et transforme une phrase sur deux en bruit blanc.
    """
    h = hashlib.sha1(f"{texte}|{vitesse}|{VOIX.name}|v2".encode()).hexdigest()[:16]
    wav = TRAVAIL / f"voix_{h}.wav"
    if wav.exists():
        return wav
    taux = json.loads(VOIX.with_suffix(".onnx.json").read_text())["audio"]["sample_rate"]
    morceaux = []
    for p in phrases(texte):
        brut = subprocess.run([str(PIPER), "-m", str(VOIX), "--output-raw", "--sentence-silence", "0",
                               "--length-scale", str(1.05 * vitesse), "--noise-scale", "0.5",
                               "--noise-w-scale", "0.6", "--volume", "0.8"],
                              input=p.encode(), check=True, capture_output=True).stdout
        morceaux.append(np.frombuffer(brut[: len(brut) // 2 * 2], dtype="<i2"))
        pause = 0.25 if p[-1] in ":;" else 0.4
        morceaux.append(np.zeros(int(pause * taux), dtype="<i2"))
    brut_wav = TRAVAIL / f"voix_{h}_brut.wav"
    with wave.open(str(brut_wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(taux)
        w.writeframes(np.concatenate(morceaux).tobytes())
    # niveau homogène entre segments, sans écrêtage
    ffmpeg("-i", brut_wav, "-af", "highpass=f=60,loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", taux,
           "-c:a", "pcm_s16le", wav)
    brut_wav.unlink()
    return wav


def visuel(seg, i):
    """Renvoie un MP4 muet (1920×1080, 15 i/s) pour le segment."""
    if "terminal" in seg:
        n = seg["terminal"]
        mp4 = TRAVAIL / f"term_{n}.mp4"
        tim, out = ICI / "sessions" / f"{n}.tim", ICI / "sessions" / f"{n}.out"
        if not mp4.exists() or mp4.stat().st_mtime < tim.stat().st_mtime:
            rendu_terminal.rendre(tim, out, str(mp4), seg.get("titre", ""), seg.get("pause_max", 1.2),
                                  acceleration=seg.get("acceleration_terminal", 1.0))
        return mp4
    if "video" in seg:
        return RACINE / seg["video"]
    img = RACINE / seg["image"]
    mp4 = TRAVAIL / f"image_{i:02d}.mp4"
    ffmpeg("-loop", "1", "-t", "1", "-i", img, "-vf",
           "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=white,fps=15",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", mp4)
    return mp4


def segment(seg, i):
    v = visuel(seg, i)
    wav = narration(seg["texte"].strip(), seg.get("vitesse", 1.0)) if seg.get("texte") else None
    dv = duree(v)
    da = duree(wav) + 0.8 if wav else 0
    total = max(dv, da, seg.get("duree_min", 0))
    sortie = TRAVAIL / f"segment_{i:02d}.mp4"
    entrees = ["-i", v]
    if wav:
        entrees += ["-i", wav]
    else:
        entrees += ["-f", "lavfi", "-i", "anullsrc=r=22050:cl=mono"]
    vitesse_video = seg.get("acceleration", 1.0)
    filtre_v = f"setpts=PTS/{vitesse_video}," if vitesse_video != 1.0 else ""
    filtre_v += f"tpad=stop_mode=clone:stop_duration={total + 1},fps=15,format=yuv420p"
    ffmpeg(*entrees, "-filter_complex",
           f"[0:v]{filtre_v}[v];[1:a]adelay=300|300,apad,aresample=44100[a]",
           "-map", "[v]", "-map", "[a]", "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "medium",
           "-crf", "20", "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2", sortie)
    return sortie, total


def main(scenario, sortie):
    TRAVAIL.mkdir(exist_ok=True)
    segs = yaml.safe_load(pathlib.Path(scenario).read_text())
    liste, t = [], 0.0
    for i, seg in enumerate(segs):
        f, d = segment(seg, i)
        liste.append(f)
        print(f"  segment {i:2d} : {d:6.1f} s  (t = {t:6.1f} s)  {seg.get('titre', seg.get('image', seg.get('video', '')))}",
              flush=True)
        t += d
    concat = TRAVAIL / "concat.txt"
    concat.write_text("".join(f"file '{f}'\n" for f in liste))
    ffmpeg("-f", "concat", "-safe", "0", "-i", concat, "-c", "copy", "-movflags", "+faststart", sortie)
    print(f"{sortie} : {t / 60:.1f} min")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
