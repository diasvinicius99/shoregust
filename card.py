#!/usr/bin/env python3
"""Gera o card (JPEG 1080x1350) e a legenda com o vento do dia seguinte.

uso: python3 card.py --contato email@exemplo.com [--dia AAAA-MM-DD] [--json arquivo]

Saídas: cards/AAAA-MM-DD.jpg, cards/AAAA-MM-DD.txt e saida/previsao.json.
Com vento ou chuva acima do limite, não gera card: grava saida/aviso.md.
"""
import argparse
import json
import math
import os
import sys
import unicodedata
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

from praias import SETORES, ranking, setor

AQUI = Path(__file__).resolve().parent
BRT = ZoneInfo("America/Sao_Paulo")
URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact?lat=-27.58&lon=-48.54"
LIMITE_VENTO = 45  # km/h, média horária; com fator de rajada de cerca de 1,4, rajadas de uns 63 km/h
LIMITE_CHUVA = 50  # mm no dia
SEMANA = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
CREDITO = "Dados: MET Norway (CC BY 4.0), adaptados"


def log(m):
    print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


def virgula(x):
    return f"{x:.1f}".replace(".", ",")


def baixar(contato):
    log("previsão: baixando de api.met.no")
    agente = f"shoregust/1.0 (github.com/diasvinicius99/shoregust; {contato})"
    pedido = urllib.request.Request(URL, headers={"User-Agent": agente})
    with urllib.request.urlopen(pedido, timeout=30) as r:
        return json.load(r)


def ler(bruto):
    """Previsão horária em hora de Brasília; ignora passos de 6 h."""
    horas = {}
    for t in bruto["properties"]["timeseries"]:
        d = t["data"]
        if "next_1_hours" not in d:
            continue
        i = d["instant"]["details"]
        h = datetime.fromisoformat(t["time"].replace("Z", "+00:00")).astimezone(BRT)
        horas[h.replace(tzinfo=None)] = {
            "temp": i["air_temperature"], "dir": i["wind_from_direction"],
            "vento": i["wind_speed"] * 3.6,
            "nuvens": i.get("cloud_area_fraction"),
            "chuva": d["next_1_hours"]["details"]["precipitation_amount"]}
    return horas


def resumir(horas, dia):
    """Resumo do dia. Limites avaliados nas 24 h; vento do card, das 8h às 19h."""
    inicio = datetime.strptime(dia, "%Y-%m-%d")
    try:
        todas = [horas[inicio + timedelta(hours=h)] for h in range(24)]
    except KeyError:
        raise SystemExit(f"sem previsão horária completa para {dia}")
    uso = todas[8:20]
    x = sum(h["vento"] * math.sin(math.radians(h["dir"])) for h in uso)
    y = sum(h["vento"] * math.cos(math.radians(h["dir"])) for h in uso)
    soma = sum(h["vento"] for h in uso)
    origem = math.degrees(math.atan2(x, y)) % 360
    hora_pico = max(range(8, 20), key=lambda h: todas[h]["vento"])
    abrigadas, expostas = ranking(origem)
    r = {
        "dia": dia, "origem": round(origem, 1), "setor": setor(origem),
        "variavel": math.hypot(x, y) < 0.6 * soma,
        "pico": round(todas[hora_pico]["vento"]), "hora_pico": hora_pico,
        "horas": [[h, round(todas[h]["vento"])] for h in range(8, 20)],
        "maxima": round(max(h["temp"] for h in todas)),
        "chuva": round(sum(h["chuva"] for h in todas), 1),
        "vento_dia": round(max(h["vento"] for h in todas)),
        "abrigadas": abrigadas, "expostas": expostas,
    }
    severo = r["vento_dia"] >= LIMITE_VENTO or r["chuva"] >= LIMITE_CHUVA
    r["estado"] = "trava" if severo else "ok"
    return r


def fonte(tam, forte=False):
    n = "Bold" if forte else "Regular"
    for c in (f"/usr/share/fonts/opentype/inter/Inter-{n}.otf",
              f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if forte else ''}.ttf"):
        if os.path.exists(c):
            return ImageFont.truetype(c, tam)
    raise SystemExit("fonte não encontrada: instale fonts-inter ou fonts-dejavu-core")


def data_curta(dia):
    d = datetime.strptime(dia, "%Y-%m-%d")
    return f"{SEMANA[d.weekday()]}, {d:%d/%m}"


def desenhar(r, destino):
    AREIA, AZUL, MAR, CORAL, CINZA = "#FBF4E6", "#0B3954", "#087E8B", "#D1495B", "#52697A"
    im = Image.new("RGB", (1080, 1350), AREIA)
    d = ImageDraw.Draw(im)
    M = 72
    d.rectangle((0, 0, 1080, 396), fill=AZUL)
    d.text((M, 56), "SHOREGUST", font=fonte(30, True), fill="#F4C95D")
    dt = data_curta(r["dia"])
    d.text((1080 - M - d.textlength(dt, font=fonte(30)), 56), dt, font=fonte(30), fill="white")
    d.text((M, 120), f"Vento {SETORES[r['setor']]}", font=fonte(82, True), fill="white")
    d.text((M, 212), f"até {r['pico']} km/h", font=fonte(82, True), fill="white")
    sub = f"Mais forte às {r['hora_pico']}h. Máxima de {r['maxima']} °C."
    if r["variavel"]:
        sub += " Direção variável."
    d.text((M, 322), sub, font=fonte(32), fill="#D6E6EE")

    y = 440
    for x, titulo, cor, lista in ((M, "Mais abrigadas", MAR, r["abrigadas"]),
                                  (600, "Mais expostas", CORAL, r["expostas"])):
        d.text((x, y), titulo, font=fonte(36, True), fill=cor)
        for i, (p, c) in enumerate(lista):
            f = fonte(40, True)
            d.text((x, y + 60 + i * 58), p, font=f, fill=AZUL)
            if c == "lateral":
                d.text((x + d.textlength(p, font=f) + 12, y + 74 + i * 58), "lateral",
                       font=fonte(24), fill=CINZA)

    y = 790
    d.text((M, y), "Vento hora a hora (km/h)", font=fonte(30, True), fill=AZUL)
    base, alt, lar = y + 226, 120, (1080 - 2 * M) / len(r["horas"])
    for i, (h, v) in enumerate(r["horas"]):
        x = M + i * lar
        k = max(alt * v / max(r["pico"], 30), 2)
        d.rounded_rectangle((x + 8, base - k, x + lar - 8, base), min(6, k / 2),
                            fill=CORAL if h == r["hora_pico"] else MAR)
        for s, yy, f in ((str(v), base - k - 32, fonte(24, True)), (f"{h}h", base + 10, fonte(24))):
            d.text((x + (lar - d.textlength(s, font=f)) / 2, yy), s, font=f, fill=AZUL)

    y = 1086
    d.rounded_rectangle((M, y, 1080 - M, y + 136), 20, fill="#F4C95D")
    d.text((M + 32, y + 24), f"Chuva no dia: {virgula(r['chuva'])} mm", font=fonte(36, True), fill=AZUL)
    d.text((M + 32, y + 78), "Confira a balneabilidade no site do IMA antes de entrar.",
           font=fonte(29), fill=AZUL)
    d.text((M, 1248), "Praia abrigada: o vento da terra leva boia e prancha para fora.",
           font=fonte(25), fill=CINZA)
    d.text((M, 1288), f"{CREDITO}. Previsão pode mudar.", font=fonte(23), fill=CINZA)
    im.save(destino, "JPEG", quality=90)


def etiqueta(praia):
    """Nome da praia como hashtag: minúsculas, sem acento e sem espaço."""
    s = unicodedata.normalize("NFD", praia.lower())
    return "#" + "".join(c for c in s if c.isalnum())


def hashtags(r):
    """Sempre 5, o máximo do Instagram: 3 fixas e 2 praias abrigadas do dia."""
    do_dia = [etiqueta(p) for p, c in r["abrigadas"] if c == "abrigada"][:2]
    fixas = ["#florianopolis", "#praiasdefloripa", "#previsaodotempo"]
    return " ".join((fixas + do_dia + ["#praia", "#vento"])[:5])


def legenda(r):
    def nomes(lista):
        return ", ".join(p + (" (lateral)" if c == "lateral" else "") for p, c in lista)
    d = datetime.strptime(r["dia"], "%Y-%m-%d")
    variavel = " A direção varia ao longo do dia." if r["variavel"] else ""
    return (
        f"Vento e praia em Florianópolis: {SEMANA[d.weekday()]}, {d:%d/%m/%Y}\n\n"
        f"Vento {SETORES[r['setor']]} até {r['pico']} km/h, mais forte às {r['hora_pico']}h.{variavel}\n"
        f"Máxima de {r['maxima']} °C. Chuva no dia: {virgula(r['chuva'])} mm.\n\n"
        f"Mais abrigadas: {nomes(r['abrigadas'])}.\n"
        f"Mais expostas: {nomes(r['expostas'])}.\n\n"
        "Praia abrigada tem vento de terra: cuidado com boia, prancha e inflável. "
        "Abrigo do vento não garante mar calmo. Siga os guarda-vidas.\n"
        "Previsão sujeita a mudança. Não substitui avisos da Defesa Civil e do INMET.\n\n"
        f"{CREDITO}.\n\n{hashtags(r)}\n")


def aviso(r):
    return (f"Card de {r['dia']} não gerado.\n\n"
            f"- Vento médio horário máximo no dia: {r['vento_dia']} km/h (limite: {LIMITE_VENTO})\n"
            f"- Chuva no dia: {virgula(r['chuva'])} mm (limite: {LIMITE_CHUVA})\n\n"
            "As páginas das hospedagens mostram o aviso e indicam a Defesa Civil. "
            f"Nada será publicado no Instagram para essa data.\n\n{CREDITO}.\n")


def main():
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--contato", default=os.environ.get("CONTATO"))
    a.add_argument("--json", help="usa uma previsão já baixada")
    a.add_argument("--dia", default=f"{datetime.now(BRT) + timedelta(days=1):%Y-%m-%d}")
    a.add_argument("--raiz", type=Path, default=AQUI)
    a = a.parse_args()
    cards, saida = a.raiz / "cards", a.raiz / "saida"
    cards.mkdir(parents=True, exist_ok=True)
    saida.mkdir(parents=True, exist_ok=True)
    # Se algo falhar adiante, as páginas encontram "falha", nunca a previsão anterior.
    (saida / "previsao.json").write_text('{"estado": "falha"}\n')
    if not a.json and not a.contato:
        sys.exit("informe --contato ou a variável CONTATO (exigência da MET Norway)")
    bruto = json.loads(Path(a.json).read_text()) if a.json else baixar(a.contato)
    r = resumir(ler(bruto), a.dia)
    r["gerado"] = f"{datetime.now(BRT):%Y-%m-%d %H:%M}"
    log(f"{r['dia']}: vento {SETORES[r['setor']]} ({r['origem']:.0f} graus), pico {r['pico']} km/h "
        f"às {r['hora_pico']}h, máxima {r['maxima']} °C, chuva {virgula(r['chuva'])} mm")
    if r["estado"] == "trava":
        (saida / "aviso.md").write_text(aviso(r))
        log("TRAVA: tempo severo previsto, card não gerado")
    else:
        desenhar(r, cards / f"{r['dia']}.jpg")
        (cards / f"{r['dia']}.txt").write_text(legenda(r))
        log(f"card: cards/{r['dia']}.jpg")
    (saida / "previsao.json").write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"estado={r['estado']}\ndia={r['dia']}\n")


if __name__ == "__main__":
    main()
