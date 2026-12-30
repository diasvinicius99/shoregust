#!/usr/bin/env python3
"""Gera o Reel com as imagens de hoje do GOES-19 sobre o Sul do Brasil.

uso: python3 satelite.py [--destino PASTA]

Mostra somente o que o satélite observou nas últimas 9 h, sem previsão.
Imagens: GeoColor, setor SSA, NOAA/NESDIS/STAR. A frase "nuvens de oeste para leste"
descreve a animação de 30/12/2026: confira o movimento antes de reusar.
"""
import argparse
import io
import math
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

from card import BRT, log
from cinema import (A, AMARELO, BRANCO, FPS, L, QUENTE, TAXA, concluir, creditos, escrever, fechar, gravar, impacto,
                    ruido, suave)

Image.MAX_IMAGE_PIXELS = None  # as imagens do setor têm até 31 megapixels
GOES = "https://cdn.star.nesdis.noaa.gov/GOES19/ABI/SECTOR/ssa/GEOCOLOR/"
AGENTE = "shoregust-reel/1.0"

# Tempos do roteiro, em segundos.
NUVENS, HORA, FIM, ASSINA, T = 2.4, 4.4, 6.0, 6.9, 8.4
CAUDA = T - FIM  # as primeiras imagens tocam no fim, para emendar com o começo
FUSAO = .4  # meia duração da passagem da última imagem para a primeira

# Recorte e enquadramentos, em pixels da imagem de 7200x4320.
AMPLO = (2500, 100, 5100, 4220)
ALVO, CENTRO = (4150, 1750), (3825, 2190)
LARGURA, LARGURA_MIN = 2222, 1500


# Imagens ------------------------------------------------------------------

def curl(url, destino=None):
    """Com curl, cada tentativa tem tempo máximo real, mesmo em conexão lenta."""
    args = ["curl", "-sSf", "-m", "30", "--retry", "2", "-A", AGENTE, url] + (["-o", str(destino)] if destino else [])
    r = subprocess.run(args, capture_output=True)
    if r.returncode:
        raise SystemExit(f"NOAA não respondeu: {r.stderr.decode().strip()}")
    return r.stdout


def imagens(cache, horas=9):
    """Baixa os recortes das últimas horas; devolve os horários (AAAADDDHHMM, UTC)."""
    cache.mkdir(parents=True, exist_ok=True)
    nomes = sorted(set(re.findall(r"(\d{11})_GOES19-ABI-ssa-GEOCOLOR-3600x2160", curl(GOES).decode())))
    inicio = datetime.now(timezone.utc) - timedelta(hours=horas)
    nomes = [n for n in nomes if n >= f"{inicio:%Y%j%H%M}"]
    if len(nomes) < horas * 6 * .8:
        raise SystemExit(f"só {len(nomes)} imagens do GOES-19 nas últimas {horas} h: vídeo não gerado")
    log(f"GOES-19: {len(nomes)} imagens, {nomes[0]} a {nomes[-1]} UTC")

    def recortar(n):
        destino = cache / f"{n}_3.jpg"
        if not destino.exists():
            dados = curl(f"{GOES}{n}_GOES19-ABI-ssa-GEOCOLOR-3600x2160.jpg")
            tmp = destino.with_suffix(".tmp")
            Image.open(io.BytesIO(dados)).convert("RGB").crop([v // 2 for v in AMPLO]).save(tmp, "JPEG", quality=95)
            tmp.replace(destino)
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(recortar, nomes))
    return nomes


def hora_imagem(nome):
    return datetime.strptime(nome, "%Y%j%H%M").replace(tzinfo=timezone.utc).astimezone(BRT).replace(tzinfo=None)


# Desenho ------------------------------------------------------------------

@lru_cache(6)
def recorte(cache, nome):
    return Image.open(Path(cache) / f"{nome}_3.jpg").convert("RGB")


class Filme:
    def __init__(self, cache, nomes):
        self.cache, self.nomes = str(cache), nomes
        y = np.linspace(0, 1, A)[:, None]
        x = np.linspace(-1, 1, L)[None, :]
        vinheta = 1 - .45 * np.clip((x ** 2 + ((y - .5) * 2) ** 2) / 2, 0, 1) ** 1.3
        topo = 1 - .45 * np.clip((.40 - y) / .25, 0, 1)
        self.luz = (vinheta * topo)[..., None].astype("float32")

    def janela(self, s):
        """A câmera se aproxima e volta em um ciclo, igual no começo e no fim do vídeo."""
        f = (1 + math.cos(2 * math.pi * s / T)) / 2
        w = LARGURA_MIN + (LARGURA - LARGURA_MIN) * f
        cx, cy = (i + (c - i) * f for i, c in zip(ALVO, CENTRO))
        h = w * A / L
        return cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2

    def posicao(self, s):
        """Posição na sequência; s negativo é a cauda, com as primeiras imagens."""
        return min(max((s + CAUDA + FUSAO) / (T + FUSAO), 0), 1) * (len(self.nomes) - 1)

    def satelite(self, s, caixa):
        i, f = divmod(self.posicao(s), 1)
        i = int(i)

        def ver(n):
            box = [(v - AMPLO[k % 2]) / 2 for k, v in enumerate(caixa)]
            return recorte(self.cache, self.nomes[n]).resize((L, A), Image.BICUBIC, box=box)
        im = ver(i)
        # Transição entre duas imagens reais consecutivas; nenhuma nuvem é criada.
        return Image.blend(im, ver(i + 1), f) if f > .02 and i + 1 < len(self.nomes) else im

    def instante(self, s):
        """Hora de Brasília da imagem que está na tela."""
        i, f = divmod(self.posicao(s if s < FIM else s - T), 1)
        return hora_imagem(self.nomes[int(i)]) + timedelta(minutes=10 * f)

    def quadro(self, k):
        s = (k % round(T * FPS)) / FPS
        caixa, volta = self.janela(s), suave((s - FIM + FUSAO) / (2 * FUSAO))
        im = self.satelite(s if volta < 1 else s - T, caixa)
        if 0 < volta < 1:
            im = Image.blend(im, self.satelite(s - T, caixa), volta)
        a = np.clip((np.asarray(im, "float32") / 255 - .03) * 1.12, 0, 1) * self.luz
        im = Image.fromarray((a * 255).astype("uint8"))
        agora = self.instante(s)
        if s < NUVENS - .1:
            escrever(im, [("OLHA O QUE", BRANCO), ("CRUZOU O SUL", BRANCO), ("HOJE", AMARELO)], 300)
        elif NUVENS <= s < HORA - .1:
            escrever(im, [("NUVENS DE", BRANCO), ("OESTE", QUENTE), ("PARA LESTE", QUENTE)], 300, s - NUVENS, 150)
        elif HORA <= s < FIM:
            escrever(im, [(f"{agora:%H:%M}", BRANCO)], 290, s - HORA, 330)
        elif s >= FIM:
            escrever(im, [("DAÍ DEU", BRANCO), ("PRA VER?", AMARELO)], 300, s - FIM)
            if s >= ASSINA:
                escrever(im, [("Comente a cidade", BRANCO), ("@shoregust", AMARELO)], 690, s - ASSINA, 96)
        if not HORA <= s < FIM:
            escrever(im, [(f"{agora:%H:%M}", BRANCO)], 1000, tam=130)
        creditos(im, [f"{agora:%d/%m/%Y}, horário de Brasília", "Imagens: NOAA/GOES-19"])
        return im


def som():
    """Vento que cresce e recua, com um golpe grave na pergunta final. Tudo sintetizado."""
    n = round(T * TAXA)
    t = np.arange(n) / TAXA
    g = np.random.default_rng(19)
    nivel = np.interp(t, [0, 2, FIM, FIM + .5, T], [.3, .5, 1, .45, .3])
    rajada = 1 + .28 * np.sin(2 * np.pi * 4 * t / T) + .16 * np.sin(2 * np.pi * 9 * t / T + 1)
    x = np.stack([.17 * nivel * (.9 * ruido(g, n, 190, .8) + .55 * ruido(g, n, 520, .5) * rajada
                                 + .3 * nivel * ruido(g, n, 1300, .4) * rajada) for _ in range(2)])
    return fechar(x + impacto(t, FIM, 9, .6) * np.interp(t, [T - .8, T - .05], [1, 0]))


def legenda(ini, fim):
    return [f"O Sul do Brasil visto do espaço em {fim:%d/%m/%Y}, das {ini:%Hh%M} às {fim:%Hh%M}. "
            "Daí deu pra ver? Comente a sua cidade.",
            "Imagens: NOAA/GOES-19.",
            "#suldobrasil #satelite #goes19 #nuvens #meteorologia"]


def main():
    raiz = Path(__file__).resolve().parent
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--destino", type=Path, default=raiz / "reels")
    a.add_argument("--cache", type=Path, default=raiz / "saida" / "goes19")
    a = a.parse_args()
    nomes = imagens(a.cache)
    gravar("satelite", Filme, (a.cache, nomes), som(), T, a.destino)
    concluir("satelite", legenda(hora_imagem(nomes[0]), hora_imagem(nomes[-1])), a.destino)


if __name__ == "__main__":
    main()
