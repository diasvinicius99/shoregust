#!/usr/bin/env python3
"""Gera o Reel "Vai chover na virada?", com 10 capitais em contagem regressiva.

uso: python3 virada.py [--destino PASTA]

Baixa a MET Norway (22h de 31/12 às 2h de 01/01), o INMET (noite de 31/12) e os
avisos do INMET. Respostas: "seco", as duas fontes sem chuva; "chuva fraca", as duas
com chuva e menos de 1 mm; "leva guarda-chuva", as duas com chuva e 1 mm ou mais;
"pode pingar", as fontes divergem. Cidade com aviso de chuva ou tempestade do INMET em
vigor entre 22h e 2h mostra só o aviso (tipo, nível e validade), que prevalece sobre os milímetros. Ordem:
sem aviso, pelos milímetros e, no empate, pelo INMET; depois, com aviso, pela severidade.
Avisos de outro tipo, como onda de calor, vão na legenda. Sem resposta completa do INMET, o vídeo não é gerado.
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
         "leva guarda-chuva": ("#3566D6", "#0D1C4F"), "aviso": ("#8A4468", "#2A1020")}
NIVEIS = {"Perigo Potencial": 1, "Perigo": 2, "Grande Perigo": 3}
TELA = ("chuva", "tempestade")  # tipos de aviso que trocam a tela da cidade
ABERTURA, SEM_AVISO, COM_AVISO, FINAL, ASSINA, MAXIMO = 1.8, 1.8, 2.6, 2.2, .5, 24  # s
ENTRADA, CLARAO = .15, .1  # s: entrada do texto e clarão da troca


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


def ler_avisos(bruto):
    """Avisos do INMET em vigor entre 22h e 2h, por capital, do mais ao menos severo."""
    r = {n: [] for n in CIDADES}
    unicos = {a["id_aviso"]: a for grupo in ("hoje", "futuro") for a in bruto[grupo] if not a["encerrado"]}
    for a in unicos.values():
        ini, fim = (datetime.fromisoformat(f"{a['data_' + x][:10]} {a['hora_' + x]}") for x in ("inicio", "fim"))
        if ini >= INICIO + timedelta(hours=4) or fim <= INICIO:
            continue
        codigos = set(a["geocodes"].replace(" ", "").split(","))
        for n, c in CIDADES.items():
            if c[2] in codigos:
                r[n].append({"tipo": a["descricao"], "nivel": a["severidade"], "grau": NIVEIS[a["severidade"]],
                             "ini": ini, "fim": fim})
    for n, lista in r.items():
        juntos = []
        for a in sorted(lista, key=lambda a: a["ini"]):
            # Avisos iguais e seguidos (23h59 e 0h) valem como um período só.
            igual = next((b for b in juntos if (b["tipo"], b["nivel"]) == (a["tipo"], a["nivel"])
                          and a["ini"] <= b["fim"] + timedelta(minutes=1)), None)
            if igual:
                igual["fim"] = max(igual["fim"], a["fim"])
            else:
                juntos.append(a)
        r[n] = sorted(juntos, key=lambda a: -a["grau"])
    return r


def consultar_avisos():
    try:
        return ler_avisos(baixar(AVISOS))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise SystemExit(f"avisos do INMET indisponíveis ({type(e).__name__}: {e}). Vídeo não gerado; "
                         "o que está na pasta é antigo, não publique")


def na_tela(avisos):
    return [a for a in avisos if any(p in a["tipo"].lower() for p in TELA)]


def validade(a):
    def hora(h):
        return f"{h:%d/%m} {h.hour}h" + (f"{h:%M}" if h.minute else "")
    return f"{hora(a['ini'])} a {hora(a['fim'])}"


def ordenar(lista):
    """Sem aviso, do mais seco ao mais chuvoso; depois, com aviso, do menos ao mais severo."""
    return sorted(lista, key=lambda c: (c["avisos"][0]["grau"] if c["avisos"] else 0, c["mm"], nivel_inmet(c["inmet"])))


def entradas(lista):
    """Instante de entrada de cada cidade e, por último, o da tela final."""
    r = [ABERTURA]
    for c in lista:
        r.append(round(r[-1] + (COM_AVISO if c["avisos"] else SEM_AVISO), 3))
    return r


def duracao(lista):
    return round(entradas(lista)[-1] + FINAL, 3)


def batida(tempo_de_tela):
    """Intervalo entre batidas, perto de 0,6 s, com número inteiro delas por tela."""
    return tempo_de_tela / round(tempo_de_tela / .6)


def abertura(lista):
    """Só promete chuva na última cidade se as duas fontes confirmarem."""
    if lista[-1]["resposta"] == "leva guarda-chuva" and not lista[-1]["avisos"]:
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
        self.lista, self.entra, self.T = lista, entradas(lista), duracao(lista)
        self.y, self.x = np.mgrid[0:A:4, 0:L:4].astype("float32")
        g = np.random.default_rng(12)
        self.pontos = g.uniform((-.1, -.1, .3, 0), (1.1, 1.1, 1, 1), (130, 4))  # x, y, tamanho e fase

    def fundo(self, claro, escuro, s, clarao=0):
        """Luz que gira uma volta por vídeo, para emendar o fim com o começo."""
        a = 2 * math.pi * s / self.T
        cx, cy = 540 + 380 * math.cos(a), 800 + 420 * math.sin(a)
        f = np.exp(-((self.x - cx) ** 2 + (self.y - cy) ** 2) / (2 * 620 ** 2))[..., None]
        im = rgb(escuro) + (rgb(claro) - rgb(escuro)) * f + 45 * clarao
        return Image.fromarray(np.clip(im, 0, 255).astype("uint8")).resize((L, A), Image.BILINEAR)

    def mover(self, im, gotas, s, zoom):
        """Estrelas (gotas = 0) ou chuva atrás do texto, com aproximação lenta."""
        camada = Image.new("RGBA", (L, A))
        d = ImageDraw.Draw(camada)
        for x, y, tam, fase in self.pontos[:gotas or 90]:
            if gotas:
                y = (y + .1 + s * (.55 + .5 * tam)) % 1.2 - .1
            px, py = 540 + (x - .5) * L * zoom, 960 + (y - .5) * A * zoom
            if gotas:
                d.line((px, py, px - 9 * tam, py + 62 * tam * zoom), fill=(205, 232, 255, int(95 * tam)), width=4)
            else:
                brilho = .5 + .5 * math.sin(2 * math.pi * (round(3 + 6 * fase) * s / self.T + fase))
                r = 4.5 * tam * zoom
                d.ellipse((px - r, py - r, px + r, py + r), fill=(255, 255, 255, int(50 + 130 * brilho)))
        im.paste(camada, (0, 0), camada)

    def quadro(self, k):
        s = (k % round(self.T * FPS)) / FPS
        fim = self.entra[-1]
        if ABERTURA <= s < fim:
            n = max(i for i, e in enumerate(self.entra[:-1]) if e <= s + 1e-6)
            c, t, tela = self.lista[n], s - self.entra[n], self.entra[n + 1] - self.entra[n]
            aviso = c["avisos"][0] if c["avisos"] else None
            tipo = "aviso" if aviso else c["resposta"]
            im = self.fundo(*CORES[tipo], s, max(0, 1 - t / CLARAO))
            self.mover(im, {"seco": 0, "pode pingar": 22, "chuva fraca": 55, "leva guarda-chuva": 120, "aviso": 70}[tipo],
                       s, 1.02 + .05 * t)
            if not aviso:
                colar(im, simbolo_em(c["resposta"], t))
            # O número pulsa a cada batida, junto com o som.
            pulso = math.exp(-8 * (t % batida(tela)))
            conta = Image.new("RGBA", (L, A))
            ImageDraw.Draw(conta).text((SEGURA[0], 445), str(len(self.lista) - n), font=letra(round(190 * (1 + .14 * pulso))),
                                       fill=(255, 255, 255, int(120 + 120 * pulso)), anchor="ls")
            im.paste(conta, (0, 0), conta)
            dt = t * .2 / ENTRADA  # a entrada de escrever() dura 0,2 s
            escrever(im, [(c["nome"].upper(), BRANCO)], 460, dt, 165)
            if aviso:
                escrever(im, [("TEM AVISO", AMARELO), ("DO INMET", AMARELO)], 640, dt, 130)
                escrever(im, [(aviso["tipo"], BRANCO), (aviso["nivel"], BRANCO)], 915, dt, 84)
                escrever(im, [(validade(aviso), BRANCO)], 1105, dt, 58, "ExtraBold")
                creditos(im, ["Aviso oficial do INMET, pode mudar"])
                return im
            escrever(im, [(c["resposta"].upper(), AMARELO)], 860, dt, 140)
            escrever(im, [(dado(c), BRANCO)], 1000, dt, 84)
        else:
            im = self.fundo("#1D4E89", "#07162B", s)
            # Aproxima e afasta em um ciclo do vídeo, sem salto na emenda.
            self.mover(im, 0, s, 1.08 - .06 * math.cos(2 * math.pi * s / self.T))
            if s < ABERTURA:
                escrever(im, abertura(self.lista), 300, tam=190)
                if s >= .6:
                    escrever(im, [(f"{len(self.lista)} CAPITAIS", BRANCO)], 940, s - .6, 130)
            else:
                escrever(im, [("FALTOU A SUA?", BRANCO), ("COMENTA", AMARELO)], 300, s - fim, 190)
                if s >= fim + ASSINA:
                    escrever(im, [("@shoregust", BRANCO)], 680, s - fim - ASSINA, 100)
                    escrever(im, [("Avisos: avisos.inmet.gov.br", AMARELO)], 830, s - fim - ASSINA, 68, "ExtraBold")
        escrever(im, [("previsão, pode mudar", BRANCO)], 1100, tam=48, peso="ExtraBold")
        creditos(im, [CREDITO, "Conferência: INMET"])
        return im


def simbolo_em(tipo, t):
    camada = Image.new("RGBA", (L, A))
    k = 1 + .15 * math.exp(-20 * t)
    lado = round(250 * k)
    im = simbolo(tipo, t).resize((lado, lado), Image.LANCZOS)
    camada.paste(im, (540 - lado // 2, 740 - lado // 2), im)
    return camada


def som(lista):
    """Um tique por cidade, batidas no ritmo do número e golpe na última. Tudo sintetizado."""
    entra, total = entradas(lista), duracao(lista)
    n = round(total * TAXA)
    t = np.arange(n) / TAXA
    g = np.random.default_rng(31)
    leito = .06 * (1 + .5 * np.sin(2 * np.pi * 6 * t / total))
    x = np.stack([leito * ruido(g, n, 160, .8) for _ in range(2)])
    chiado = ruido(g, n, 3200, .4)
    for i, (ini, prox) in enumerate(zip(entra, entra[1:])):
        for b in range(round((prox - ini) / batida(prox - ini))):
            quando = ini + b * batida(prox - ini)
            u, liga, forca = np.maximum(t - quando, 0), t >= quando, 1 if b == 0 else .3
            # Tique seco, um pouco mais agudo a cada cidade; as batidas internas são mais leves.
            x += forca * liga * np.exp(-70 * u) * (.5 * np.sin(2 * np.pi * (880 + 45 * i) * u) + .16 * chiado)
            x += impacto(t, quando, 1.6, forca * (.24 + .02 * i))
    ultima = entra[-2]
    x += impacto(t, ultima, 9, .75) * np.interp(t, [total - .8, total - .05], [1, 0])
    # Crescendo de dois segundos até a última cidade.
    x += .16 * np.interp(t, [ultima - 2, ultima - .02, ultima], [0, 1, 0]) * ruido(g, n, 900, .6)
    return fechar(x)


def juntar(nomes):
    return " e ".join(filter(None, [", ".join(nomes[:-1]), nomes[-1]]))


def legenda(lista, atualizada):
    def descrever(chave):
        grupos = {}
        for c in lista:
            for a in c[chave]:
                grupos.setdefault((a["grau"], a["tipo"], a["nivel"]), []).append(c["nome"])
        return "; ".join(f"{tipo} ({nivel}) em {juntar(n)}" for (_, tipo, nivel), n in sorted(grupos.items()))
    avisos = "; ".join(filter(None, (descrever("avisos"), descrever("outros"))))
    avisos = f"Avisos do INMET em vigor na virada: {avisos}. " if avisos else "Nenhuma das 10 tem aviso do INMET na virada. "
    return ["Vai chover na virada? 10 capitais, das 22h às 2h. Faltou a sua? Comenta.",
            f"{avisos}Consulte avisos.inmet.gov.br.",
            "Sem aviso, da mais seca à mais chuvosa: seco, MET Norway e INMET sem chuva; chuva fraca, as duas com menos "
            "de 1 mm; leva guarda-chuva, 1 mm ou mais; pode pingar, as fontes divergem. "
            f"Previsão de {atualizada:%d/%m às %Hh%M}, pode mudar. {CREDITO}.",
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
    avisos = consultar_avisos()
    lista = ordenar([{**avaliar(n, *d), "avisos": na_tela(avisos[n]),
                      "outros": [a for a in avisos[n] if a not in na_tela(avisos[n])]} for n, d in dados.items()])
    for c in lista:
        texto = "; ".join(f"{a['tipo']}, {a['nivel']}, {validade(a)}" for a in c["avisos"])
        if c["outros"]:
            log(f"{c['nome']}: na legenda, " + "; ".join(f"{a['tipo']}, {a['nivel']}" for a in c["outros"]))
        log(f"{c['nome']}: {'AVISO ' + texto if texto else c['resposta']} | {dado(c)}, INMET \"{c['inmet']}\"")
    rodadas = sorted(m["properties"]["meta"]["updated_at"] for m, _ in dados.values())
    g = rodadas[0]  # a legenda informa a mais antiga
    log(f"MET Norway: atualizações de {g} a {rodadas[-1]}")
    if rodadas[-1][:13] != g[:13]:
        log("atenção: cidades com atualizações diferentes; repita em até 30 min para igualar")
    log(f"duração: {duracao(lista):.1f} s")
    if duracao(lista) > MAXIMO:
        log(f"atenção: há mais cidades com aviso e o vídeo passa de {MAXIMO} s")
    gravar("virada", Contagem, (lista,), som(lista), duracao(lista), a.destino)
    concluir("virada", legenda(lista, datetime.fromisoformat(g.replace("Z", "+00:00")).astimezone(BRT)), a.destino)


if __name__ == "__main__":
    main()
