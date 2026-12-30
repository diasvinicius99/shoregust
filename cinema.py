"""Base dos Reels em estilo de trailer: texto, som sintetizado e codificação."""
import os
import shutil
import subprocess
import tempfile
from functools import lru_cache
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from card import log
from reel import DRIVE

L, A, FPS, TAXA = 1080, 1920, 30, 48000
SEGURA = (65, 280, 1015, 1250)  # fora desta caixa, a interface do Instagram pode cobrir
MAX_BYTES = 3_500_000
BRANCO, AMARELO, FRIO, QUENTE = "#FFFFFF", "#F4C95D", "#7FD6FF", "#FF8A4C"


@lru_cache(64)
def letra(tam, nome="Black"):
    return ImageFont.truetype(f"/usr/share/fonts/opentype/inter/InterDisplay-{nome}.otf", tam)


def suave(x):
    x = min(max(x, 0), 1)
    return x * x * (3 - 2 * x)


def colar(im, camada):
    """Cola uma camada RGBA com sombra difusa."""
    caixa = camada.getbbox()
    if not caixa:
        return
    m = 40
    caixa = (max(caixa[0] - m, 0), max(caixa[1] - m, 0), min(caixa[2] + m, L), min(caixa[3] + m, A))
    c = camada.crop(caixa)
    sombra = c.getchannel("A").filter(ImageFilter.GaussianBlur(14)).point(lambda v: int(v * .75))
    im.paste("#000000", caixa[:2], sombra)
    im.paste(c, caixa[:2], c)


def escrever(im, linhas, y, dt=1, tam=170, peso="Black"):
    """Linhas (texto, cor) no maior corpo que cabe; dt é o tempo desde a entrada."""
    d = ImageDraw.Draw(im)
    while max(d.textlength(x, font=letra(tam, peso)) for x, _ in linhas) > SEGURA[2] - SEGURA[0]:
        tam -= 2
    camada = Image.new("RGBA", (L, A))
    c = ImageDraw.Draw(camada)
    for i, (x, cor) in enumerate(linhas):
        c.text((SEGURA[0], y + i * tam), x, font=letra(tam, peso), fill=cor)
    if 0 <= dt < .2:
        k = 1 + .12 * (1 - suave(dt / .2))
        camada = camada.transform((L, A), Image.AFFINE, (1 / k, 0, SEGURA[0] * (1 - 1 / k), 0, 1 / k, y * (1 - 1 / k)),
                                  Image.BICUBIC)
    colar(im, camada)


def creditos(im, linhas):
    camada = Image.new("RGBA", (L, A))
    d = ImageDraw.Draw(camada)
    for i, x in enumerate(reversed(linhas)):
        d.text((SEGURA[0], SEGURA[3] - 38 - 36 * i), x, font=letra(28, "ExtraBold"), fill=BRANCO,
               stroke_width=3, stroke_fill="#0A1016")
    colar(im, camada)


def ruido(gerador, n, centro, oitavas):
    """Ruído filtrado na frequência: periódico, sem estalo na emenda do vídeo."""
    freq = np.fft.rfftfreq(n, 1 / TAXA)
    forma = np.exp(-.5 * (np.log2(np.maximum(freq, 1) / centro) / oitavas) ** 2)
    x = np.fft.irfft(np.fft.rfft(gerador.standard_normal(n)) * forma, n)
    return x / x.std()


def impacto(t, inicio, duracao=9, forca=1):
    """Golpe grave; a saturação gera harmônicos audíveis no celular."""
    u = np.maximum(t - inicio, 0)
    fase = 2 * np.pi * (46 * u + 62 / 9 * (1 - np.exp(-9 * u)))
    return forca * (t >= inicio) * np.tanh(2.6 * np.sin(fase) * np.exp(-u * 19 / duracao))


def fechar(x, pico=.84):
    """Limita, normaliza e converte estéreo (2, n) em PCM de 16 bits."""
    x = np.tanh(1.15 * x)
    return (x.T * pico / np.abs(x).max() * 32767).astype("<i2").tobytes()


FILME = None


def _iniciar(classe, args):
    global FILME
    FILME = classe(*args)


def _bytes(k):
    return FILME.quadro(k).tobytes()


def gravar(nome, classe, args, som, duracao, destino):
    """Renderiza classe(*args).quadro(k), junta o som e codifica em duas passagens."""
    destino.mkdir(parents=True, exist_ok=True)
    n = round(duracao * FPS)
    saida = destino / f"{nome}.mp4"
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "som.raw").write_bytes(som)
        ff = ["ffmpeg", "-y", "-loglevel", "error"]
        bruto = subprocess.Popen(
            [*ff, "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{L}x{A}", "-r", str(FPS), "-i", "-", "-vf",
             "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "ultrafast",
             "-crf", "6", str(tmp / "bruto.mkv")], stdin=subprocess.PIPE)
        with Pool(max(1, min(6, (os.cpu_count() or 2) - 2)), _iniciar, (classe, args)) as pool:
            for k, b in enumerate(pool.imap(_bytes, range(n), chunksize=8)):
                bruto.stdin.write(b)
                if k % 90 == 89:
                    log(f"{nome}: {k + 1}/{n} quadros")
        bruto.stdin.close()
        if bruto.wait():
            raise SystemExit("o ffmpeg falhou")
        taxa = int(MAX_BYTES * .93 * 8 / duracao - 128_000)
        comum = ["-i", tmp / "bruto.mkv", "-c:v", "libx264", "-preset", "fast", "-b:v", taxa, "-maxrate", taxa * 2,
                 "-bufsize", taxa * 3, "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                 "-passlogfile", tmp / "passe"]
        for extra in ([*comum, "-pass", 1, "-an", "-f", "null", "-"],
                      ["-f", "s16le", "-ar", TAXA, "-ac", 2, "-i", tmp / "som.raw", *comum, "-pass", 2, "-map", "1:v",
                       "-map", "0:a", "-c:a", "aac", "-b:a", "128k", "-t", duracao, "-movflags", "+faststart", saida]):
            subprocess.run([*ff, *map(str, extra)], check=True)
    if saida.stat().st_size >= MAX_BYTES:
        raise SystemExit("arquivo acima do limite de 3,5 MB")
    classe(*args).quadro(0).save(destino / f"{nome}.jpg", "JPEG", quality=92)
    log(f"{nome}.mp4: {saida.stat().st_size / 1e6:.2f} MB")


def concluir(nome, legenda, destino):
    (destino / f"{nome}.txt").write_text("\n".join(legenda) + "\n")
    if DRIVE.is_dir() and DRIVE.resolve() != destino.resolve():
        for fim in ("mp4", "jpg", "txt"):
            shutil.copyfile(destino / f"{nome}.{fim}", DRIVE / f"{nome}.{fim}")
        log(f"{nome}: cópia em {DRIVE}")
