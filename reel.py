#!/usr/bin/env python3
"""Gera Reels (MP4 1080x1920, 30 fps, sem áudio) com vento sobre a Ilha de Santa Catarina.

uso: python3 reel.py {virada,vira_vento,boia} [--destino PASTA]

"virada" baixa a previsão mais recente da MET Norway e do INMET a cada execução.
Saídas: NOME.mp4, NOME.jpg (capa, igual ao primeiro quadro) e NOME.txt (legenda).
Se a pasta 03_REELS do Drive existir, recebe uma cópia dos três arquivos.
Requer python3-pil, python3-numpy e ffmpeg.
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import urllib.request
from datetime import datetime
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw  # noqa: F401 (usado nos testes)

from card import BRT, CREDITO, LIMITE_CHUVA, LIMITE_VENTO, URL, etiqueta, fonte, ler, log, virgula
from ilha import CONTINENTE, ILHA, POSICOES
from praias import SETORES, classe, setor

L, A, FPS = 1080, 1920, 30
# Texto somente nesta caixa: fora dela, a interface do Instagram pode cobrir.
SEGURA = (65, 280, 1015, 1250)
MAR, TERRA, COSTA = "#0A2F45", "#1B5A70", "#5E94A3"
BRANCO, AMARELO = "#FFFFFF", "#F4C95D"
CORES = {"abrigada": "#56D0D6", "lateral": "#C4CDD2", "exposta": "#FF8576"}
ESMAECER = 0.2  # s
NORDESTE, SUL = 45, 180
EXEMPLOS = ("Jurerê", "Ingleses", "Pântano do Sul")
INMET = "https://apiprevmet3.inmet.gov.br/previsao/4205407"
DRIVE = Path.home() / "GoogleDrive/01_TRABALHO/WINDWARD/03_REELS"


# Conteúdo -----------------------------------------------------------------

def baixar(url, contato=None):
    agente = "windward-reel/1.0" + (f" ({contato})" if contato else "")
    pedido = urllib.request.Request(url, headers={"User-Agent": agente})
    with urllib.request.urlopen(pedido, timeout=40) as r:
        return json.load(r)


def noite_inmet(previsao):
    """Texto do INMET para a noite de 31/12. Sem ele, o vídeo não é gerado."""
    try:
        return previsao["4205407"]["31/12/2026"]["noite"]["resumo"]
    except (KeyError, TypeError):
        raise SystemExit("INMET sem previsão para a noite de 31/12: vídeo não gerado")


def exemplos(vento):
    """Linhas da tela com as praias de exemplo agrupadas por classe."""
    grupos = {}
    for p in EXEMPLOS:
        grupos.setdefault(classe(p, vento), []).append(p)
    return [(f"{', '.join(ps)}: {c}{'s' if len(ps) > 1 else ''}", CORES[c]) for c, ps in grupos.items()]


def nuvens(pct):
    return ("céu nublado" if pct > 85 else "muitas nuvens" if pct > 50
            else "algumas nuvens" if pct > 15 else "céu limpo")


def tela(ini, fim, *linhas):
    """Linhas: (texto, cor). Todas no mesmo corpo."""
    return {"ini": ini, "fim": fim, "linhas": linhas}


def virada(fontes):
    bruto, resumo = fontes["met"], noite_inmet(fontes["inmet"])
    pancada = any(x in resumo.lower() for x in ("pancada", "trovoada"))
    horas = ler(bruto)
    ano = 2026
    try:
        janela = [horas[datetime(ano, 12, 31, h)] for h in (21, 22, 23)]
        janela += [horas[datetime(ano + 1, 1, 1, h)] for h in (0, 1)]
    except KeyError:
        raise SystemExit("sem previsão horária completa para a virada")
    chuva = round(sum(h["chuva"] for h in janela), 1)
    if chuva >= LIMITE_CHUVA or max(round(h["vento"]) for h in janela) >= LIMITE_VENTO:
        raise SystemExit("TRAVA: tempo severo previsto na virada, vídeo não gerado")
    meia = janela[3]
    if chuva == 0:
        resposta = ("Sem chuva prevista", "das 21h às 2h")
    else:
        inicio = "Pouca" if chuva < 1 else "Sim, fraca" if chuva < 5 else "Sim"
        resposta = (f"{inicio}: {virgula(chuva)} mm", "das 21h às 2h")
    ceu, vento = nuvens(meia["nuvens"]), SETORES[setor(meia["dir"])]
    g = datetime.fromisoformat(bruto["properties"]["meta"]["updated_at"].replace("Z", "+00:00")).astimezone(BRT)
    telas = [
        (2.3, ("Vai chover", BRANCO), ("na virada", AMARELO), ("em Floripa?", BRANCO)),
        (2.2, (resposta[0], AMARELO), (resposta[1], BRANCO)),
        (1.8, ("Meia-noite:", BRANCO), (f"{meia['temp']:.0f} °C, {ceu}", AMARELO)),
        (1.6, (f"Vento {vento}", BRANCO), (f"de {meia['vento']:.0f} km/h", AMARELO)),
        (1.9, (f"Atualizada {g:%d/%m}, {g:%Hh%M}", BRANCO), ("A previsão pode mudar", AMARELO)),
    ]
    creditos = ["Dados: MET Norway", "(CC BY 4.0), adaptados"]
    aviso = ""
    if pancada:
        telas.insert(2, (2.2, ("Pancada isolada", AMARELO), ("ainda é possível", BRANCO)))
        creditos.append("Pancadas: INMET")
        aviso = " Pancada isolada ainda é possível, segundo o INMET."
    fins = [round(sum(x[0] for x in telas[:i + 1]), 1) for i in range(len(telas))]
    return {
        "duracao": fins[-1], "azimutes": [(0, meia["dir"])], "creditos": creditos,
        "telas": [tela(ini, fim, *x[1:]) for ini, fim, x in zip([0] + fins, fins, telas)],
        "legenda": [
            f"Vai chover na virada em Floripa? {resposta[0]} {resposta[1]}.{aviso}",
            f"Meia-noite: {meia['temp']:.0f} °C, {ceu} e vento {vento} de {meia['vento']:.0f} km/h.",
            f"Previsão atualizada em {g:%d/%m às %Hh%M}. Pode mudar. {CREDITO}.",
            "#florianopolis #reveillon #virada #previsaodotempo #chuva"],
    }


def vira_vento(_):
    return {
        # Giro pelo norte e oeste, como na passagem de frente fria; volta pelo leste.
        "duracao": 11.5, "azimutes": [(0, 45), (5.3, 45), (6.1, -180), (10.4, -180), (11.3, -315)],
        "praias": [(5.7, 6), (10.8, 11.1)],
        "telas": [
            tela(0, 2.8, ("Praia boa ontem,", BRANCO), ("ruim hoje?", BRANCO), ("Foi o vento.", AMARELO)),
            tela(2.8, 5.8, ("Nordeste:", BRANCO), *exemplos(NORDESTE)),
            tela(5.8, 8.9, ("Sul:", BRANCO), *exemplos(SUL)),
            tela(8.9, 11.5, ("Olhe o vento", AMARELO), ("antes de sair", BRANCO)),
        ],
        "legenda": [
            "Praia boa ontem, ruim hoje? Foi o vento.",
            "Com nordeste, Jurerê e Ingleses ficam expostas e Pântano do Sul, abrigada. Com sul, é o contrário.",
            "Olhe o vento antes de sair. Abrigo do vento não garante mar calmo.",
            " ".join(["#florianopolis", "#praiasdefloripa"] + [etiqueta(p) for p in EXEMPLOS])],
    }


def boia(_):
    return {
        "duracao": 11, "azimutes": [(0, SUL)], "boia": (1.0, 9.6),
        "telas": [
            tela(0, 3, ("O mar parece calmo.", BRANCO), ("O vento leva", AMARELO), ("sua boia.", AMARELO)),
            tela(3, 5.7, ("Vento de terra", AMARELO), ("alisa a água na beira", BRANCO)),
            tela(5.7, 8, ("e empurra a boia", BRANCO), ("para longe", AMARELO)),
            tela(8, 11, ("Fique perto do", BRANCO), ("guarda-vidas.", BRANCO), ("Emergência 193", AMARELO)),
        ],
        "legenda": [
            "Vento que sopra da terra alisa a água na beira e empurra boias, pranchas e infláveis para fora.",
            "Se a boia for embora, não nade atrás dela: chame o guarda-vidas.",
            "Fique perto do guarda-vidas. Emergência: 193.",
            "#segurancanomar #guardavidas #boia #praia #vento"],
    }


VIDEOS = {"virada": virada, "vira_vento": vira_vento, "boia": boia}


# Desenho ------------------------------------------------------------------

def projetar(pontos, zoom):
    lon0, lat0, x0, y0, esc = zoom
    p = np.asarray(pontos, float)
    return np.c_[x0 + (p[:, 0] - lon0) * esc * math.cos(math.radians(27.6)), y0 - (p[:, 1] - lat0) * esc]


ZOOM_ILHA = (-48.47, -27.61, 640, 1060, 1650)
ZOOM_NORTE = (-48.4605, -27.4275, 540, 1130, 9000)


def mapa(zoom):
    s = 2
    im = Image.new("RGB", (L * s, A * s), MAR)
    d = ImageDraw.Draw(im)
    for contorno in (CONTINENTE, ILHA):
        p = [tuple(q) for q in projetar(contorno, zoom) * s]
        d.polygon(p, fill=TERRA if contorno is ILHA else "#123F55")
        d.line(p + p[:1], fill=COSTA if contorno is ILHA else "#2C6076", width=3 * s, joint="curve")
    return im.resize((L, A), Image.LANCZOS)


def interpolar(pares, t):
    return float(np.interp(t, [p[0] for p in pares], [p[1] for p in pares]))


class Cena:
    """Todo movimento é função periódica do tempo, para o fim emendar no começo."""

    def __init__(self, roteiro):
        self.r, self.T = roteiro, roteiro["duracao"]
        self.zoom = ZOOM_NORTE if "boia" in roteiro else ZOOM_ILHA
        self.fundo = mapa(self.zoom)
        self.n = round(self.T * FPS)
        # Deslocamento acumulado do vento, em pixels, com extensão periódica.
        az = np.radians([interpolar(roteiro["azimutes"], (k + .5) / FPS) for k in range(self.n)])
        passo = 230 / FPS * np.c_[-np.sin(az), np.cos(az)]
        self.W = np.vstack([[0, 0], np.cumsum(passo, 0)])
        g = np.random.default_rng(7)
        m = 520
        self.ciclos = g.integers(4, 7, m)
        self.fase = g.random(m)
        self.origem = g.random((m, 7, 2)) * [L + 500, A + 500] - 250
        self.brilho = g.uniform(.35, 1, m)
        self.onda = np.c_[g.uniform(18, 42, m), g.random(m) * 2 * np.pi]
        # Partículas mais discretas atrás do texto.
        y = np.arange(A)
        self.veu = 1 - .75 * np.clip(np.minimum((y - 200) / 80, (700 - y) / 80), 0, 1)

    def desloc(self, t):
        q = np.asarray(t) * FPS
        volta, resto = np.floor(q / self.n), np.mod(q, self.n)
        i = np.minimum(resto.astype(int), self.n - 1)
        f = (resto - i)[..., None]
        return volta[..., None] * self.W[-1] + self.W[i] * (1 - f) + self.W[i + 1] * f

    def particulas(self, t):
        vida = self.T / self.ciclos
        total = t / vida + self.fase
        idade = (total % 1) * vida
        origem = self.origem[np.arange(len(vida)), np.floor(total).astype(int) % self.ciclos]
        pts = []
        for j in range(14):
            i = np.maximum(idade - j * .05, 0)
            p = origem + self.desloc(t - idade + i) - self.desloc(t - idade)
            onda = self.onda[:, 0] * np.sin(2 * np.pi * i / vida + self.onda[:, 1])
            pts.append(p + np.c_[onda, onda * .4])
        forca = np.sin(np.pi * idade / vida) * self.brilho
        m = Image.new("L", (L * 2, A * 2))
        d = ImageDraw.Draw(m)
        P = np.array(pts) * 2
        for j in range(12, -1, -1):
            for k in range(len(vida)):
                d.line((*P[j, k], *P[j + 1, k]), fill=int(215 * forca[k] * (1 - j / 13)), width=6)
        a = np.asarray(m.resize((L, A), Image.BOX)) * self.veu[:, None]
        return Image.fromarray(a.astype("uint8"))

    def opacidade(self, k, t):
        """Primeira tela inteira no quadro 0; reaparece no fim para fechar o ciclo."""
        telas, e = self.r["telas"], ESMAECER
        s = telas[k]
        if k == 0:
            if t >= self.T - e:
                return (t - self.T + e) / e
            return float(np.clip((s["fim"] - t) / e, 0, 1))
        fim = s["fim"] - (e if k == len(telas) - 1 else 0)
        return float(np.clip(min((t - s["ini"]) / e, (fim - t) / e), 0, 1))

    def texto(self, im, k, op):
        linhas = self.r["telas"][k]["linhas"]
        base = ImageDraw.Draw(im)
        tam = 108
        while max(base.textlength(x, font=fonte(tam, True)) for x, _ in linhas) > SEGURA[2] - SEGURA[0]:
            tam -= 2
        if len(linhas) > 3:
            tam = min(tam, 78)
        camada = im.copy()
        d = ImageDraw.Draw(camada)
        for i, (x, cor) in enumerate(linhas):
            d.text((SEGURA[0], SEGURA[1] + i * tam * 1.14), x, font=fonte(tam, True), fill=cor,
                   stroke_width=4, stroke_fill=MAR)
        return Image.blend(im, camada, op)

    def pontos(self, d, t):
        (a, b), (c, e) = self.r["praias"]
        peso = float(np.clip((t - a) / (b - a), 0, 1) - np.clip((t - c) / (e - c), 0, 1))
        for p, xy in zip(EXEMPLOS, projetar([POSICOES[p] for p in EXEMPLOS], self.zoom)):
            cores = [np.array([int(CORES[classe(p, v)][i:i + 2], 16) for i in (1, 3, 5)]) for v in (NORDESTE, SUL)]
            cor = tuple(int(v) for v in cores[0] * (1 - peso) + cores[1] * peso)
            raio = 24 + 8 * math.sin(math.pi * peso)
            d.ellipse((xy[0] - raio, xy[1] - raio, xy[0] + raio, xy[1] + raio), fill=cor, outline=BRANCO, width=5)

    def boia(self, im, t):
        ini, fim = self.r["boia"]
        q = float(np.clip((t - ini) / (fim - ini), 0, 1))
        # Some ao longe e reaparece na praia antes do fim do ciclo.
        op = 1 - np.clip((t - fim) / .5, 0, 1) if t < fim + .6 else np.clip((t - self.T + .7) / .5, 0, 1)
        if t >= fim + .6:
            q = 0
        x = 540 + 26 * math.sin(2 * math.pi * 2 * t / self.T) * min(1, 4 * q)
        y = 1075 - 330 * q ** 1.25
        raio, s = 62 - 26 * q, 2
        c = Image.new("RGBA", (300, 300))
        d = ImageDraw.Draw(c)
        r = raio * s
        for i in range(8):
            d.pieslice((150 - r, 150 - r, 150 + r, 150 + r), i * 45 + 60 * q, (i + 1) * 45 + 60 * q,
                       fill="#FF7A3D" if i % 2 else BRANCO)
        d.ellipse((150 - r * .5, 150 - r * .5, 150 + r * .5, 150 + r * .5), fill=MAR)
        c = c.resize((150, 150), Image.LANCZOS)
        c.putalpha(c.getchannel("A").point(lambda v: int(v * op)))
        im.paste(c, (round(x - 75), round(y - 75)), c)

    def quadro(self, k):
        t = (k % self.n) / FPS
        im = self.fundo.copy()
        im.paste("#DCEBF1", (0, 0), self.particulas(t))
        d = ImageDraw.Draw(im)
        if "praias" in self.r:
            self.pontos(d, t)
        if "boia" in self.r:
            self.boia(im, t)
        contorno = {"stroke_width": 3, "stroke_fill": "#0C3348"}
        y = SEGURA[3] - 52
        d.text((SEGURA[0], y), "@windwardscience", font=fonte(38, True), fill=AMARELO, **contorno)
        creditos = self.r.get("creditos", [])
        for i, x in enumerate(creditos):
            d.text((SEGURA[0], y - 10 - 34 * (len(creditos) - i)), x, font=fonte(27), fill=BRANCO, **contorno)
        for i in range(len(self.r["telas"])):
            op = self.opacidade(i, t)
            if op > 0:
                im = self.texto(im, i, op)
        return im


CENA = None


def _iniciar(roteiro):
    global CENA
    CENA = Cena(roteiro)


def _bytes(k):
    return CENA.quadro(k).tobytes()


def gravar(nome, roteiro, destino):
    n = round(roteiro["duracao"] * FPS)
    log(f"{nome}: {n} quadros")
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{L}x{A}",
         "-r", str(FPS), "-i", "-", "-an", "-vf", "scale=out_color_matrix=bt709:out_range=tv",
         "-c:v", "libx264", "-preset", "fast", "-crf", "21", "-pix_fmt", "yuv420p", "-colorspace", "bt709",
         "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart",
         str(destino / f"{nome}.mp4")], stdin=subprocess.PIPE)
    with Pool(max(1, min(6, (os.cpu_count() or 2) - 2)), _iniciar, (roteiro,)) as pool:
        for k, b in enumerate(pool.imap(_bytes, range(n), chunksize=4)):
            ff.stdin.write(b)
            if k % 90 == 89:
                log(f"{nome}: {k + 1}/{n}")
    ff.stdin.close()
    if ff.wait():
        raise SystemExit(f"{nome}: o ffmpeg falhou")
    Cena(roteiro).quadro(0).save(destino / f"{nome}.jpg", "JPEG", quality=92)
    (destino / f"{nome}.txt").write_text("\n".join(roteiro["legenda"]) + "\n")
    log(f"{nome}: {destino / nome}.mp4")


def main():
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("video", choices=VIDEOS)
    a.add_argument("--destino", type=Path, default=Path(__file__).resolve().parent / "reels")
    a.add_argument("--json", type=Path, help="previsão da MET Norway já baixada (virada)")
    a.add_argument("--inmet", type=Path, help="previsão do INMET já baixada (virada)")
    a.add_argument("--contato", default=os.environ.get("CONTATO"), help="identificação na MET Norway")
    a = a.parse_args()
    fontes = {}
    if a.video == "virada":
        for nome, arquivo, url, contato in (("met", a.json, URL, a.contato), ("inmet", a.inmet, INMET, None)):
            try:
                fontes[nome] = json.loads(arquivo.read_text()) if arquivo else baixar(url, contato)
            except (OSError, ValueError) as e:
                raise SystemExit(f"{nome.upper()} não respondeu ({e}): vídeo não gerado")
        log(f"INMET, noite de 31/12: {noite_inmet(fontes['inmet'])}")
    a.destino.mkdir(parents=True, exist_ok=True)
    gravar(a.video, VIDEOS[a.video](fontes), a.destino)
    if DRIVE.is_dir() and DRIVE.resolve() != a.destino.resolve():
        for fim in ("mp4", "jpg", "txt"):
            shutil.copyfile(a.destino / f"{a.video}.{fim}", DRIVE / f"{a.video}.{fim}")
        log(f"{a.video}: cópia em {DRIVE}")


if __name__ == "__main__":
    main()
