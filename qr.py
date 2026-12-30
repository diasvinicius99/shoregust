#!/usr/bin/env python3
"""Gera o cartaz A5 (PDF) com o nome da hospedagem e o QR da página.

uso: python3 qr.py SLUG [--destino PASTA]

Requer python3-pil e python3-qrcode.
"""
import argparse
from datetime import datetime
from pathlib import Path

import qrcode
from PIL import Image, ImageDraw

from card import fonte
from clientes import carregar, endereco

DESTINO = Path.home() / "GoogleDrive/01_TRABALHO/WINDWARD/02_CARTAZES"
L, A = 1748, 2480  # A5 a 300 dpi


def linhas(d, texto, f, largura):
    saida = [""]
    for p in texto.split():
        tentativa = f"{saida[-1]} {p}".strip()
        if d.textlength(tentativa, font=f) <= largura or not saida[-1]:
            saida[-1] = tentativa
        else:
            saida.append(p)
    return saida


def nome_ajustado(d, nome):
    """Maior corpo em que o nome cabe em até duas linhas."""
    for tam in range(130, 50, -6):
        f = fonte(tam, True)
        ls = linhas(d, nome, f, L - 280)
        if len(ls) <= 2 and all(d.textlength(x, font=f) <= L - 280 for x in ls):
            return ls, f, tam
    raise SystemExit("nome longo demais para o cartaz")


def cartaz(nome, url):
    AZUL, AREIA = "#0B3954", "#FBF4E6"
    im = Image.new("RGB", (L, A), AREIA)
    d = ImageDraw.Draw(im)
    def centro(y, texto, f, cor):
        d.text(((L - d.textlength(texto, font=f)) / 2, y), texto, font=f, fill=cor)
    d.rectangle((0, 0, L, 620), fill=AZUL)
    centro(110, "WINDWARD", fonte(52, True), "#F4C95D")
    ls, f, tam = nome_ajustado(d, nome)
    y = 370 - len(ls) * tam * 0.6
    for i, texto in enumerate(ls):
        centro(y + i * tam * 1.2, texto, f, "white")
    centro(700, "Qual praia está abrigada do vento?", fonte(76, True), AZUL)
    centro(815, "¿Qué playa está protegida del viento?", fonte(54), AZUL)
    centro(890, "Which beach is sheltered from the wind?", fonte(54), AZUL)

    q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_Q, box_size=1, border=4)
    q.add_data(url)
    q.make(fit=True)
    modulos = q.make_image().convert("L")
    lado = modulos.width * (1080 // modulos.width)
    x, y = (L - lado) // 2, 1010
    im.paste(modulos.resize((lado, lado), Image.NEAREST).convert("RGB"), (x, y))

    y += lado + 40
    centro(y, "Aponte a câmera · Apunte la cámara · Scan me", fonte(48, True), AZUL)
    centro(y + 76, url.removeprefix("https://"), fonte(38), "#52697A")
    centro(A - 170, "Previsão atualizada todos os dias. Siga os guarda-vidas.", fonte(38), "#52697A")
    centro(A - 112, "Dados: MET Norway (CC BY 4.0), adaptados. @windwardscience", fonte(34), "#52697A")
    return im


def main():
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("slug")
    a.add_argument("--destino", type=Path, default=DESTINO)
    a = a.parse_args()
    cliente = next((c for c in carregar() if c["slug"] == a.slug), None)
    if not cliente:
        raise SystemExit(f"{a.slug} não está em clientes.toml")
    if not a.destino.is_dir():
        raise SystemExit(f"pasta inexistente: {a.destino}")
    saida = a.destino / f"cartaz_{a.slug}.pdf"
    cartaz(cliente["nome"], endereco(a.slug)).save(
        saida, "PDF", resolution=300, quality=95, title=f"Cartaz {cliente['nome']}", author="WINDWARD")
    print(f"[{datetime.now():%H:%M:%S}] {saida}")


if __name__ == "__main__":
    main()
