#!/usr/bin/env python3
"""Gera o Reel "Vai chover na virada?", com 10 capitais em contagem regressiva.

uso: python3 virada.py [--destino PASTA]

Baixa a MET Norway (22h de 31/12 às 2h de 01/01), o INMET (noite de 31/12) e os
avisos do INMET. Respostas: "seco", as duas fontes sem chuva; "chuva fraca", as duas
com chuva e menos de 1 mm; "leva guarda-chuva", as duas com chuva e 1 mm ou mais;
"pode pingar", as fontes divergem. Ordem: pelos milímetros; no empate, pelo INMET.
"""
import argparse
import math
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw

from card import BRT, CREDITO, ler, log
from cinema import (A, AMARELO, BRANCO, FPS, L, SEGURA, TAXA, colar, concluir, creditos, escrever, fechar, gravar,
                    impacto, letra, ruido)
from reel import baixar

MET = "https://api.met.no/weatherapi/locationforecast/2.0/compact?lat={}&lon={}"
INMET = "https://apiprevmet3.inmet.gov.br/previsao/{}"
AVISOS = "https://apiprevmet3.inmet.gov.br/avisos/ativos"
# As 10 cidades usam o horário de Brasília. (latitude, longitude, código do IBGE)
CIDADES = {
    "Porto Alegre": (-30.03, -51.23, "4314902"), "Florianópolis": (-27.58, -48.54, "4205407"),
    "Curitiba": (-25.43, -49.27, "4106902"), "São Paulo": (-23.55, -46.63, "3550308"),
    "Rio de Janeiro": (-22.91, -43.17, "3304557"), "Belo Horizonte": (-19.92, -43.94, "3106200"),
    "Brasília": (-15.78, -47.93, "5300108"), "Salvador": (-12.97, -38.50, "2927408"),
    "Recife": (-8.05, -34.88, "2611606"), "Fortaleza": (-3.72, -38.54, "2304400"),
}
INICIO = datetime(2026, 12, 31, 22)
CHUVA_MM = 1.0
CORES = {"seco": ("#E08A1E", "#5B2A0C"), "pode pingar": ("#1C8C93", "#08323F"),
         "chuva fraca": ("#5A6FA8", "#141C3D"),
         "leva guarda-chuva": ("#3566D6", "#0D1C4F")}
ABERTURA, PASSO, FIM, ASSINA, T = 1.8, 1.0, 12.0, 12.8, 13.8  # s; a última cidade fica 1,2 s


# Previsão -----------------------------------------------------------------

def nivel_inmet(texto):
    """0 sem chuva, 1 chuva isolada ou chuvisco, 2 pancadas, trovoadas ou chuva."""
    x = texto.lower()
    if any(p in x for p in ("pancada", "trovoada")):
        return 2
    if "chuvisco" in x or "chuva isolada" in x:
        return 1
    return 2 if "chuva" in x else 0


def resposta(mm, inmet):
    met, outra = mm >= .05, nivel_inmet(inmet) > 0
    if met != outra:
        return "pode pingar"
    if not met:
        return "seco"
    return "leva guarda-chuva" if mm >= CHUVA_MM else "chuva fraca"


def avaliar(nome, met, inmet):
    horas = ler(met)
    try:
        janela = [horas[INICIO + timedelta(hours=k)] for k in range(4)]
        texto = inmet[CIDADES[nome][2]]["31/12/2026"]["noite"]["resumo"]
    except (KeyError, TypeError):
        raise SystemExit(f"{nome}: previsão incompleta para a virada, vídeo não gerado")
    chuva = [h["chuva"] for h in janela]
    mm = round(sum(chuva), 1)
    pico = (INICIO + timedelta(hours=chuva.index(max(chuva)))).hour
    return {"nome": nome, "mm": mm, "pico": pico, "temp": round(janela[2]["temp"]), "inmet": texto,
            "resposta": resposta(mm, texto)}


def dado(c):
    """Com chuva na MET Norway, milímetros e hora de maior volume; sem, temperatura à meia-noite."""
    if c["mm"] >= .05:
        return f"{c['mm']:.1f} mm, mais às {c['pico']}h".replace(".", ",")
    return f"{c['temp']} °C à meia-noite"


def ordenar(lista):
    """Do mais seco ao mais chuvoso: milímetros; no empate, INMET; depois, a ordem de CIDADES."""
    return sorted(lista, key=lambda c: (c["mm"], nivel_inmet(c["inmet"])))


def com_aviso(avisos):
    """Capitais com aviso de chuva ou tempestade do INMET em vigor entre 22h e 2h."""
    def quando(a, x):
        return datetime.fromisoformat(f"{a['data_' + x][:10]} {a['hora_' + x]}")
    codigos = " ".join(str(a["geocodes"]) for grupo in avisos.values() for a in grupo
                       if any(p in a["descricao"].lower() for p in ("chuva", "tempestade")) and not a["encerrado"]
                       and quando(a, "inicio") < INICIO + timedelta(hours=4) and quando(a, "fim") > INICIO)
    return [n for n, c in CIDADES.items() if c[2] in codigos]


def abertura(lista):
    """Só promete chuva na última cidade se as duas fontes confirmarem."""
    if lista[-1]["resposta"] == "leva guarda-chuva":
        return [("A ÚLTIMA", BRANCO), ("CIDADE VAI", BRANCO), ("SE MOLHAR", AMARELO)]
    return [("VAI CHOVER", BRANCO), ("NA VIRADA?", AMARELO)]


# Desenho ------------------------------------------------------------------

def rgb(cor):
    return np.array([int(cor[i:i + 2], 16) for i in (1, 3, 5)], "float32")


def simbolo(tipo, t):
    """Lua, nuvem com pingos ou guarda-chuva, em uma camada RGBA de 520x520."""
    s = 2
    im = Image.new("RGBA", (520 * s, 520 * s))
    d = ImageDraw.Draw(im)

    def e(*v):
        return [k * s for k in v]
    if tipo == "seco":
        m = Image.new("L", im.size)
        ImageDraw.Draw(m).ellipse(e(80, 80, 440, 440), fill=255)
        furo = Image.new("L", im.size, 255)
        ImageDraw.Draw(furo).ellipse(e(190, 40, 510, 360), fill=0)
        im.paste(AMARELO, (0, 0), ImageChops.multiply(m, furo))
        for x, y, f in ((350, 150, 0), (420, 260, 2), (300, 250, 4)):
            r = 13 + 6 * math.sin(6 * t + f)
            d.polygon(e(x, y - 2 * r, x + r / 2, y - r / 2, x + 2 * r, y, x + r / 2, y + r / 2, x, y + 2 * r, x - r / 2,
                        y + r / 2, x - 2 * r, y, x - r / 2, y - r / 2), fill=BRANCO)
        return im.resize((520, 520), Image.LANCZOS)
    nuvem = tipo != "leva guarda-chuva"
    pingos = {"pode pingar": ((170, 0), (350, .5)), "chuva fraca": tuple((130 + 62 * k, (k * .37) % 1) for k in range(5))
              }.get(tipo, tuple((60 + 50 * k, (k * .37) % 1) for k in range(9)))
    topo, curso = (330, 170) if nuvem else (0, 190)
    for x, f in pingos:
        y = topo + curso * ((t * 1.6 + f) % 1)
        d.line(e(x, y, x - 8, y + 34), fill="#BFE9FF", width=11 * s)
    if nuvem:
        for c in ((70, 190, 230, 350), (140, 100, 350, 310), (280, 170, 450, 340)):
            d.ellipse(e(*c), fill=BRANCO)
        d.rounded_rectangle(e(110, 260, 410, 350), 45 * s, fill=BRANCO)
    else:
        d.pieslice(e(60, 170, 460, 570), 180, 360, fill=AMARELO)
        for k in range(4):
            d.ellipse(e(60 + 100 * k, 345, 160 + 100 * k, 395), fill=(0, 0, 0, 0))
        d.line(e(260, 150, 260, 460), fill=BRANCO, width=14 * s)
        d.arc(e(200, 420, 274, 500), 0, 180, fill=BRANCO, width=14 * s)
    return im.resize((520, 520), Image.LANCZOS)


class Contagem:
    def __init__(self, lista):
        self.lista = lista
        self.y, self.x = np.mgrid[0:A:4, 0:L:4].astype("float32")

    def fundo(self, claro, escuro, s, clarao=0):
        """Luz que gira uma volta por vídeo, para emendar o fim com o começo."""
        a = 2 * math.pi * s / T
        cx, cy = 540 + 380 * math.cos(a), 800 + 420 * math.sin(a)
        f = np.exp(-((self.x - cx) ** 2 + (self.y - cy) ** 2) / (2 * 620 ** 2))[..., None]
        im = rgb(escuro) + (rgb(claro) - rgb(escuro)) * f + 90 * clarao
        return Image.fromarray(np.clip(im, 0, 255).astype("uint8")).resize((L, A), Image.BILINEAR)

    def quadro(self, k):
        s = (k % round(T * FPS)) / FPS
        if ABERTURA <= s < FIM:
            n = min(int((s - ABERTURA) / PASSO + 1e-6), len(self.lista) - 1)
            c, t = self.lista[n], s - ABERTURA - n * PASSO
            im = self.fundo(*CORES[c["resposta"]], s, math.exp(-14 * t))
            colar(im, simbolo_em(c["resposta"], t))
            conta = Image.new("RGBA", (L, A))
            ImageDraw.Draw(conta).text((SEGURA[0], 262), str(len(self.lista) - n), font=letra(200), fill=(255, 255, 255, 110))
            im.paste(conta, (0, 0), conta)
            escrever(im, [(c["nome"].upper(), BRANCO)], 460, t, 165)
            if t >= .1:
                escrever(im, [(c["resposta"].upper(), AMARELO)], 860, t - .1, 140)
            if t >= .2:
                escrever(im, [(dado(c), BRANCO)], 1000, t - .2, 84)
        else:
            im = self.fundo("#1D4E89", "#07162B", s)
            if s < ABERTURA:
                escrever(im, abertura(self.lista), 300, tam=190)
                if s >= .9:
                    escrever(im, [("10 CAPITAIS", BRANCO)], 940, s - .9, 130)
            else:
                escrever(im, [("FALTOU A SUA?", BRANCO), ("COMENTA", AMARELO)], 300, s - FIM, 190)
                if s >= ASSINA:
                    escrever(im, [("@shoregust", BRANCO)], 680, s - ASSINA, 100)
        escrever(im, [("previsão, pode mudar", BRANCO)], 1100, tam=48, peso="ExtraBold")
        creditos(im, [CREDITO, "Conferência: INMET"])
        return im


def simbolo_em(tipo, t):
    camada = Image.new("RGBA", (L, A))
    k = 1 + .25 * math.exp(-10 * t)
    lado = round(250 * k)
    im = simbolo(tipo, t).resize((lado, lado), Image.LANCZOS)
    camada.paste(im, (540 - lado // 2, 740 - lado // 2), im)
    return camada


def som():
    """Pulso grave, um tique por cidade e golpe na última. Tudo sintetizado."""
    n = round(T * TAXA)
    t = np.arange(n) / TAXA
    g = np.random.default_rng(31)
    leito = .05 * (1 + .5 * np.sin(2 * np.pi * 4 * t / T))
    x = np.stack([leito * ruido(g, n, 160, .8) for _ in range(2)])
    chiado = ruido(g, n, 3200, .4)
    for i in range(10):
        u = np.maximum(t - ABERTURA - i * PASSO, 0)
        liga = t >= ABERTURA + i * PASSO
        # Tique seco, um pouco mais agudo a cada cidade.
        x += liga * np.exp(-70 * u) * (.5 * np.sin(2 * np.pi * (880 + 45 * i) * u) + .16 * chiado)
        x += impacto(t, ABERTURA + i * PASSO, 1.6, .22 + .02 * i)
    x += impacto(t, ABERTURA + 9 * PASSO, 9, .75) * np.interp(t, [T - .8, T - .05], [1, 0])
    # Crescendo de dois segundos até a última cidade.
    fim = ABERTURA + 9 * PASSO
    x += .16 * np.interp(t, [fim - 2, fim - .02, fim], [0, 1, 0]) * ruido(g, n, 900, .6)
    return fechar(x)


def legenda(lista, atualizada, avisos=()):
    gancho = ("A última cidade da lista é a que mais deve se molhar." if lista[-1]["resposta"] == "leva guarda-chuva"
              else "Vai chover na virada?")
    aviso = ""
    if avisos:
        nomes = " e ".join(filter(None, [", ".join(avisos[:-1]), avisos[-1]]))
        aviso = f" O INMET tem aviso meteorológico para a virada em {nomes}: avisos.inmet.gov.br."
    return [f"{gancho} 10 capitais, da mais seca à mais chuvosa, das 22h às 2h. Faltou a sua? Comenta.{aviso}",
            "Critério: seco, MET Norway e INMET sem chuva; chuva fraca, as duas com chuva e menos de 1 mm; "
            "leva guarda-chuva, 1 mm ou mais; pode pingar, as fontes divergem. Ordem pelos mm; no empate, pelo INMET.",
            f"Previsão de {atualizada:%d/%m às %Hh%M}, pode mudar. {CREDITO}. Conferência: INMET.",
            "#reveillon #virada #previsaodotempo #chuva #brasil"]


def main():
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--destino", type=Path, default=Path(__file__).resolve().parent / "reels")
    a = a.parse_args()
    contato = os.environ.get("CONTATO")

    def buscar(nome):
        lat, lon, codigo = CIDADES[nome]
        try:
            return baixar(MET.format(lat, lon), contato), baixar(INMET.format(codigo))
        except (OSError, ValueError) as e:
            raise SystemExit(f"{nome}: MET Norway ou INMET não respondeu ({e}), vídeo não gerado")
    with ThreadPoolExecutor(5) as ex:
        dados = dict(zip(CIDADES, ex.map(buscar, CIDADES)))
    try:
        avisos = com_aviso(baixar(AVISOS))
    except (OSError, ValueError, KeyError) as e:
        raise SystemExit(f"avisos do INMET não consultados ({e}), vídeo não gerado")
    lista = ordenar([avaliar(n, *d) for n, d in dados.items()])
    for c in lista:
        log(f"{c['nome']}: {c['mm']:.1f} mm, INMET \"{c['inmet']}\": {c['resposta']} ({dado(c)})")
    log(f"avisos do INMET para a virada: {', '.join(avisos) or 'nenhum'}")
    rodadas = sorted(m["properties"]["meta"]["updated_at"] for m, _ in dados.values())
    g = rodadas[0]  # a legenda informa a mais antiga
    log(f"MET Norway: atualizações de {g} a {rodadas[-1]}")
    if rodadas[-1][:13] != g[:13]:
        log("atenção: cidades com atualizações diferentes; repita em até 30 min para igualar")
    gravar("virada", Contagem, (lista,), som(), T, a.destino)
    concluir("virada", legenda(lista, datetime.fromisoformat(g.replace("Z", "+00:00")).astimezone(BRT), avisos), a.destino)


if __name__ == "__main__":
    main()
