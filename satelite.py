#!/usr/bin/env python3
"""Gera o Reel da virada do vento no Sul, com imagens reais do GOES-19.

uso: python3 satelite.py [--destino PASTA]

A cidade só entra se a previsão da MET Norway confirmar, nas próximas 12 h, vento
passando de norte para sul com queda de temperatura; com menos de 3, não há vídeo.
Imagens: GeoColor, setor SSA, NOAA/NESDIS/STAR. A frase de abertura descreve o
movimento visto em 30/12/2026 (nuvens de oeste para leste): confira antes de reusar.
"""
import argparse
import io
import math
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from card import BRT, CREDITO, ler, log
from cinema import (A, AMARELO, BRANCO, FPS, L, QUENTE, TAXA, colar, concluir, creditos, escrever, fechar, gravar,
                    impacto, letra, ruido, suave)
from reel import baixar

Image.MAX_IMAGE_PIXELS = None  # as imagens do setor têm 31 megapixels
GOES = "https://cdn.star.nesdis.noaa.gov/GOES19/ABI/SECTOR/ssa/GEOCOLOR/"
MET = "https://api.met.no/weatherapi/locationforecast/2.0/compact?lat={}&lon={}"
AGENTE = "windward-reel/1.0"

# De sul para norte: (latitude, longitude). Lages entra só se faltar outra.
CIDADES = {"Torres": (-29.34, -49.73), "Criciúma": (-28.68, -49.37), "Lages": (-27.82, -50.33),
           "Florianópolis": (-27.58, -48.54), "Curitiba": (-25.43, -49.27)}
RESERVA = "Lages"

# Tempos do roteiro, em segundos.
RELOGIO, NUVENS, VIRAR, PREVISAO, ULTIMA, SILENCIO, CORTE, FIM, ASSINA, T = 1.2, 2.1, 3.4, 4.5, 4.7, 5.2, 6.2, 10.2, 11.1, 12
CAUDA = T - FIM  # as primeiras imagens tocam no fim, para emendar com o começo

# Recortes e enquadramentos, em pixels da imagem de 7200x4320.
AMPLO, PERTO = (2500, 100, 5100, 4220), (3300, 500, 5000, 2900)
ALVO, CENTRO = (4230, 1540), (3825, 2190)
LARGURA, LARGURA_FIM = 2222, 800


# Previsão -----------------------------------------------------------------

def norte(g):
    return g >= 292.5 or g <= 67.5


def sul(g):
    return 112.5 <= g <= 247.5


def virada(horas, agora):
    """Primeira hora em que o vento passa a sul, vindo de norte nas 3 h anteriores, e esfria."""
    t0 = agora.replace(minute=0, second=0, microsecond=0, tzinfo=None)
    for k in range(1, 13):
        t = t0 + timedelta(hours=k)
        antes = [horas[t - timedelta(hours=j)] for j in (1, 2, 3) if t - timedelta(hours=j) in horas]
        seguinte = horas.get(t + timedelta(hours=1))
        if t not in horas or not antes or not seguinte or not sul(horas[t]["dir"]):
            continue
        if sul(antes[0]["dir"]) or not any(norte(a["dir"]) for a in antes):
            continue
        de, para = round(antes[0]["temp"]), round(min(horas[t]["temp"], seguinte["temp"]))
        return {"hora": t, "de": de, "para": para} if de - para >= 2 else None
    return None


def escolher(previsoes, agora):
    """Até 4 cidades confirmadas, do sul para o norte, em ordem de horário."""
    v = {n: virada(ler(b), agora) for n, b in previsoes.items()}
    v = {n: x for n, x in v.items() if x}
    if len(v) > 4:
        v.pop(RESERVA, None)
    lista = sorted(({"nome": n, **x} for n, x in list(v.items())[:4]), key=lambda c: c["hora"])
    if len(lista) < 3:
        raise SystemExit(f"virada confirmada em só {len(lista)} cidades: vídeo não gerado")
    return lista


# Imagens ------------------------------------------------------------------

def curl(url, destino=None):
    """Com curl, cada tentativa tem tempo máximo real, mesmo em conexão lenta."""
    args = ["curl", "-sSf", "-m", "30", "--retry", "2", "-A", AGENTE, url] + (["-o", str(destino)] if destino else [])
    r = subprocess.run(args, capture_output=True)
    if r.returncode:
        raise SystemExit(f"NOAA não respondeu: {r.stderr.decode().strip()}")
    return r.stdout


def imagens(cache, horas=9, perto=16):
    """Baixa os recortes das últimas horas; devolve os horários (AAAADDDHHMM, UTC)."""
    cache.mkdir(parents=True, exist_ok=True)
    nomes = sorted(set(re.findall(r"(\d{11})_GOES19-ABI-ssa-GEOCOLOR-7200x4320", curl(GOES).decode())))
    inicio = datetime.now(timezone.utc) - timedelta(hours=horas)
    nomes = [n for n in nomes if n >= f"{inicio:%Y%j%H%M}"]
    if len(nomes) < horas * 6 * .8:
        raise SystemExit(f"só {len(nomes)} imagens do GOES-19 nas últimas {horas} h: vídeo não gerado")
    log(f"GOES-19: {len(nomes)} imagens, {nomes[0]} a {nomes[-1]} UTC")

    def recortar(tarefa):
        n, tamanho, sufixo, caixa, fator = tarefa
        destino = cache / f"{n}_{sufixo}.jpg"
        if not destino.exists():
            dados = curl(f"{GOES}{n}_GOES19-ABI-ssa-GEOCOLOR-{tamanho}.jpg")
            tmp = destino.with_suffix(".tmp")
            Image.open(io.BytesIO(dados)).convert("RGB").crop([v // fator for v in caixa]).save(tmp, "JPEG", quality=95)
            tmp.replace(destino)
    tarefas = [(n, "3600x2160", "3", AMPLO, 2) for n in nomes]
    tarefas += [(n, "7200x4320", "7", PERTO, 1) for n in nomes[-perto:]]
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(recortar, tarefas))
    log("GOES-19: imagens prontas")
    return nomes


def hora_imagem(nome):
    return datetime.strptime(nome, "%Y%j%H%M").replace(tzinfo=timezone.utc).astimezone(BRT).replace(tzinfo=None)


def pixel(lat, lon):
    """Projeção de grade fixa do GOES-19 (75,2° O), a 28 microrradianos por pixel."""
    def abi(lat, lon):
        a, b, h = 6378137.0, 6356752.31414, 42164160.0
        p = math.atan((b / a) ** 2 * math.tan(math.radians(lat)))
        r, d = b / math.sqrt(1 - (1 - (b / a) ** 2) * math.cos(p) ** 2), math.radians(lon + 75.2)
        x, y, z = h - r * math.cos(p) * math.cos(d), r * math.cos(p) * math.sin(d), r * math.sin(p)
        return math.asin(y / math.sqrt(x * x + y * y + z * z)), math.atan(z / x)
    # Referência medida na imagem: centro da Ilha de Santa Catarina em (4315, 1505).
    (x, y), (x0, y0) = abi(lat, lon), abi(-27.6, -48.47)
    return 4315 + (x - x0) / 28e-6, 1505 - (y - y0) / 28e-6


# Desenho ------------------------------------------------------------------

@lru_cache(6)
def recorte(cache, nome, sufixo):
    return Image.open(Path(cache) / f"{nome}_{sufixo}.jpg").convert("RGB")


class Filme:
    def __init__(self, cache, nomes, cidades):
        self.cache, self.nomes, self.cidades = str(cache), nomes, cidades
        self.passo = (FIM - CORTE) / len(cidades)
        y = np.linspace(0, 1, A)[:, None]
        x = np.linspace(-1, 1, L)[None, :]
        vinheta = 1 - .45 * np.clip((x ** 2 + ((y - .5) * 2) ** 2) / 2, 0, 1) ** 1.3
        topo = 1 - .45 * np.clip((.40 - y) / .25, 0, 1)
        self.luz = (vinheta * topo)[..., None].astype("float32")

    def janela(self, s):
        """Enquadramento no instante s; o zoom acelera e nunca para."""
        z = math.log(LARGURA / LARGURA_FIM) * ((s + CAUDA) / (CORTE + CAUDA)) ** 2
        w = LARGURA * math.exp(-z)
        f = (w - LARGURA_FIM) / (LARGURA - LARGURA_FIM)
        cx, cy = (i + (c - i) * f for i, c in zip(ALVO, CENTRO))
        h = w * A / L
        return cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2

    def posicao(self, s):
        return min((s + CAUDA) / (ULTIMA + CAUDA), 1) * (len(self.nomes) - 1)

    def satelite(self, s, caixa):
        i, f = divmod(self.posicao(s), 1)
        i = int(i)

        def ver(n):
            nome = self.nomes[n]
            dentro = all(a >= b for a, b in zip(caixa[:2], PERTO)) and all(a <= b for a, b in zip(caixa[2:], PERTO[2:]))
            perto = dentro and Path(self.cache, f"{nome}_7.jpg").exists()
            origem, fator = (PERTO, 1) if perto else (AMPLO, 2)
            box = [(v - origem[k % 2]) / fator for k, v in enumerate(caixa)]
            return recorte(self.cache, nome, "7" if perto else "3").resize((L, A), Image.BICUBIC, box=box)
        im = ver(i)
        # Transição entre duas imagens reais consecutivas; nenhuma nuvem é criada.
        return Image.blend(im, ver(i + 1), f) if f > .02 and i + 1 < len(self.nomes) else im

    def tratar(self, im, ganho=(1, 1, 1), brilho=1.0):
        a = np.asarray(im, "float32") / 255
        a = np.clip((a - .03) * 1.12, 0, 1) * self.luz * np.array(ganho, "float32") * brilho
        return Image.fromarray((np.clip(a, 0, 1) * 255).astype("uint8"))

    def relogio(self, s):
        """Hora da imagem até a última; depois, hora da previsão até a primeira virada."""
        ultima, alvo = hora_imagem(self.nomes[-1]), self.cidades[0]["hora"]
        if s <= ULTIMA:
            i, f = divmod(self.posicao(s), 1)
            return hora_imagem(self.nomes[int(i)]) + timedelta(minutes=10 * f)
        quase = max(alvo - timedelta(minutes=30), ultima)
        if s <= SILENCIO:
            return ultima + (quase - ultima) * ((s - ULTIMA) / (SILENCIO - ULTIMA))
        return quase + (alvo - timedelta(seconds=1) - quase) * ((s - SILENCIO) / (CORTE - SILENCIO))

    def marcar(self, im, caixa, ativa=None, pulso=0):
        d = ImageDraw.Draw(im)
        e = L / (caixa[2] - caixa[0])
        for c in self.cidades:
            x, y = pixel(*CIDADES[c["nome"]])
            x, y = (x - caixa[0]) * e, (y - caixa[1]) * e
            r = 13
            d.ellipse((x - r, y - r, x + r, y + r), fill=AMARELO, outline="#0A1016", width=3)
            if c["nome"] == ativa or ativa is None:
                q = 30 + pulso
                d.ellipse((x - q, y - q, x + q, y + q), outline=AMARELO, width=6)

    def cidade(self, s):
        n = min(int((s - CORTE) / self.passo), len(self.cidades) - 1)
        c, t = self.cidades[n], s - CORTE - n * self.passo
        # Cada cidade entra por corte seco, com a câmera seguindo o vento para o norte.
        x, y = pixel(*CIDADES[c["nome"]])
        w = 760 - 30 * t
        tremor = (9 if n == 0 else 5) * math.exp(-7 * t)
        dx, dy = tremor * math.sin(71 * t), tremor * math.cos(57 * t) + 22 * t
        caixa = (x - w / 2 + dx, y - w * 1380 / L + dy, x + w / 2 + dx, y + w * (A - 1380) / L + dy)
        im = self.satelite(CORTE, caixa).filter(ImageFilter.GaussianBlur(3))
        im = self.tratar(im, (.60, .88, 1.22), .62 + 1.0 * math.exp(-9 * t))
        self.marcar(im, caixa, c["nome"], 70 * math.exp(-6 * t))
        q = 1 - (1 - min(t / .65, 1)) ** 3
        temp = c["de"] + (c["para"] - c["de"]) * q
        camada = Image.new("RGBA", (L * 2, A * 2))
        d = ImageDraw.Draw(camada)

        def e(*v):
            return [2 * k for k in v]
        x, y0, y1, base = 130, 620, 1000, 15
        def altura(g):
            return y1 - 30 - (g - base) / 20 * (y1 - y0 - 60)
        cor = tuple(int(a + (b - a) * q) for a, b in zip((255, 122, 60), (96, 200, 255)))
        d.rounded_rectangle(e(x - 36, y0, x + 36, y1 + 30), 72, fill=(255, 255, 255, 60), outline=BRANCO, width=10)
        d.ellipse(e(x - 60, y1 - 30, x + 60, y1 + 90), fill=cor, outline=BRANCO, width=10)
        d.rectangle(e(x - 21, altura(temp), x + 21, y1 + 20), fill=cor)
        for g in range(base, base + 21, 2):
            d.line(e(x + 48, altura(g), x + 70, altura(g)), fill=BRANCO, width=8)
        # Seta no sentido do vento: de norte aponta para baixo; de sul, para cima.
        volta = 1 - math.exp(-8 * t) * math.cos(9 * t)
        ang = math.radians(180 - 180 * volta)
        cx, cy, r = 905, 800, 125
        pts = [(0, -r), (r * .72, -r * .05), (r * .26, -r * .05), (r * .26, r), (-r * .26, r), (-r * .26, -r * .05),
               (-r * .72, -r * .05)]
        d.polygon([(2 * (cx + a * math.cos(ang) - b * math.sin(ang)), 2 * (cy + a * math.sin(ang) + b * math.cos(ang)))
                   for a, b in pts], fill=AMARELO)
        colar(im, camada.resize((L, A), Image.LANCZOS))
        numero = Image.new("RGBA", (L, A))
        ImageDraw.Draw(numero).text((245, 625), f"{temp:.0f}°", font=letra(310), fill=BRANCO)
        colar(im, numero)
        escrever(im, [(c["nome"].upper(), BRANCO)], 285, t, 150)
        escrever(im, [(f"{c['hora'].hour}h", AMARELO)], 425, t, 150)
        return im

    def quadro(self, k):
        s = (k % round(T * FPS)) / FPS
        linhas = ["Imagens: NOAA/GOES-19"]
        if s >= FIM:  # fim: imagens iniciais, que levam ao quadro 0
            im = self.tratar(self.satelite(s - T, self.janela(s - T)))
            escrever(im, [("EU AVISO", BRANCO), ("QUANDO VIRAR.", AMARELO)], 300, s - FIM)
            if s >= ASSINA:
                escrever(im, [("@windwardscience", BRANCO)], 600, s - ASSINA, 100)
        elif s >= CORTE:
            im = self.cidade(s)
        else:
            noite = suave((s - ULTIMA) / (CORTE - ULTIMA))
            quente = suave((s - NUVENS) / 2)
            caixa = self.janela(s)
            im = self.tratar(self.satelite(s, caixa), (1 + .03 * quente, 1, 1 - .05 * quente), 1 - .55 * noite)
            if s >= VIRAR:
                self.marcar(im, caixa, None, 60 * max(0, 1 - (s - VIRAR) / .35) + 5 * math.sin(9 * s))
            hora = f"{self.relogio(s):%H:%M}"
            if s < NUVENS - .1:
                escrever(im, [("OLHA O QUE", BRANCO), ("ESTÁ CRUZANDO", BRANCO), ("O SUL", AMARELO)], 300)
            elif NUVENS <= s < VIRAR - .1:
                escrever(im, [("NUVENS DE", BRANCO), ("OESTE", QUENTE), ("PARA LESTE", QUENTE)], 300, s - NUVENS, 150)
            elif VIRAR <= s < PREVISAO:
                escrever(im, [("O VENTO", BRANCO), ("VAI VIRAR", AMARELO)], 300, s - VIRAR)
            if s >= PREVISAO:
                escrever(im, [(hora, BRANCO)], 290, s - PREVISAO, 330)
            elif s >= RELOGIO:
                escrever(im, [(hora, BRANCO)], 1040, s - RELOGIO, 130)
        if ULTIMA <= s < FIM:
            escrever(im, [("previsão, pode mudar", BRANCO)], 1110 if s >= CORTE else 640, tam=52, peso="ExtraBold")
            linhas.append(CREDITO)
        creditos(im, linhas)
        return im


def som(cidades):
    """Vento crescente, 1 s de silêncio e um impacto grave por cidade. Tudo sintetizado."""
    n = round(T * TAXA)
    t = np.arange(n) / TAXA
    g = np.random.default_rng(19)
    piso = .10
    nivel = np.interp(t, [0, 2, 4.4, SILENCIO - .02, SILENCIO, FIM - .8, T], [piso, .24, .62, 1, 0, 0, piso])
    brilho = np.interp(t, [0, SILENCIO, SILENCIO + .01, T], [0, 1, 0, 0])
    rajada = 1 + .28 * np.sin(2 * np.pi * 5 * t / T) + .16 * np.sin(2 * np.pi * 13 * t / T + 1)
    x = np.stack([.17 * nivel * (.9 * ruido(g, n, 190, .8) + .55 * ruido(g, n, 520, .5) * rajada
                                 + brilho * (.6 * ruido(g, n, 1300, .4) * rajada + .22 * ruido(g, n, 3800, .6)))
                  for _ in range(2)])
    passo = (FIM - CORTE) / len(cidades)
    estalo = ruido(g, n, 150, 1), ruido(g, n, 1800, 1)
    golpes = np.zeros(n)
    for i in range(len(cidades)):
        ini = CORTE + i * passo
        u, forca = np.maximum(t - ini, 0), .75 if i == 0 else .5
        golpes *= np.where(t >= ini, np.exp(-6 * u), 1)
        golpes += impacto(t, ini, 9 if i in (0, len(cidades) - 1) else 6, forca)
        golpes += forca * (t >= ini) * (estalo[0] * np.exp(-14 * u) * .45 + estalo[1] * np.exp(-45 * u) * .25)
    return fechar(x + golpes * np.interp(t, [T - .8, T - .05], [1, 0]))


def legenda(cidades, atualizada):
    lista = [f"{c['nome']} {c['hora'].hour}h ({c['de']} para {c['para']} °C)" for c in cidades]
    return [f"O vento vira para sul e a temperatura cai: {', '.join(lista[:-1])} e {lista[-1]}.",
            f"Previsão de {atualizada:%d/%m às %Hh%M}, pode mudar. Imagens: NOAA/GOES-19. {CREDITO}.",
            "#suldobrasil #previsaodotempo #vento #satelite #meteorologia"]


def main():
    raiz = Path(__file__).resolve().parent
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--destino", type=Path, default=raiz / "reels")
    a.add_argument("--cache", type=Path, default=raiz / "saida" / "goes19")
    a = a.parse_args()
    with ThreadPoolExecutor(5) as ex:
        contato = os.environ.get("CONTATO")
        previsoes = dict(zip(CIDADES, ex.map(lambda p: baixar(MET.format(*p), contato), CIDADES.values())))
    cidades = escolher(previsoes, datetime.now(BRT))
    for c in cidades:
        log(f"confirmada: {c['nome']}, {c['hora']:%d/%m %Hh}, {c['de']} para {c['para']} °C")
    args = (a.cache, imagens(a.cache), cidades)
    gravar("satelite", Filme, args, som(cidades), T, a.destino)
    g = min(b["properties"]["meta"]["updated_at"] for b in previsoes.values())
    concluir("satelite", legenda(cidades, datetime.fromisoformat(g.replace("Z", "+00:00")).astimezone(BRT)), a.destino)


if __name__ == "__main__":
    main()
