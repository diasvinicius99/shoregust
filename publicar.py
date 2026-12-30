#!/usr/bin/env python3
"""Publica o card no Instagram pela API oficial (graph.facebook.com, Unified Login).

uso: python3 publicar.py --dia AAAA-MM-DD --imagem URL [--ensaio]

Só publica com PUBLICAR=sim, IG_USER_ID (ID numérico da conta profissional) e
IG_TOKEN (usuário do sistema, com instagram_basic e instagram_content_publish). Sem PUBLICAR=sim, faz ensaio.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

AQUI = Path(__file__).resolve().parent
API = "https://graph.facebook.com/" + os.environ.get("IG_API_VERSAO", "v27.0")


def log(m):
    print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


def chamar(caminho, token, dados=None, **consulta):
    """GET, ou POST quando há dados. O token vai no cabeçalho, fora da URL."""
    url = f"{API}/{caminho}"
    if consulta:
        url += "?" + urllib.parse.urlencode(consulta)
    corpo = urllib.parse.urlencode(dados).encode() if dados else None
    pedido = urllib.request.Request(url, data=corpo, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(pedido, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            msg = json.load(e)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            msg = "sem detalhe"
        raise SystemExit(f"Instagram respondeu HTTP {e.code} em {caminho.split('/')[-1]}: "
                         f"{msg.replace(token, '***')}")


def conferir_imagem(url, tentativas=6, espera=10):
    """O link raw pode levar alguns segundos para responder após o push."""
    for n in range(tentativas):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                tipo = r.headers.get_content_type()
                if tipo == "image/jpeg":
                    return
                raise SystemExit(f"o link da imagem devolveu {tipo}, não image/jpeg")
        except urllib.error.URLError as e:
            log(f"imagem ainda indisponível ({e}), tentativa {n + 1} de {tentativas}")
            if n + 1 < tentativas:
                time.sleep(espera)
    raise SystemExit("imagem inacessível pelo link público")


def ja_publicada(dia, registro, conta, token):
    """Consulta o registro local e as legendas recentes da conta."""
    if dia in registro:
        return True
    br = f"{dia[8:]}/{dia[5:7]}/{dia[:4]}"
    recentes = chamar(f"{conta}/media", token, fields="caption", limit=20).get("data", [])
    return any(br in m.get("caption", "").split("\n")[0] for m in recentes)


def publicar(url, legenda, conta, token, tentativas=30, espera=10):
    log(f"conta: @{chamar(conta, token, fields='username')['username']}")
    envio = chamar(f"{conta}/media", token, {"image_url": url, "caption": legenda})["id"]
    for _ in range(tentativas):
        estado = chamar(envio, token, fields="status_code")["status_code"]
        log(f"processamento: {estado}")
        if estado == "FINISHED":
            # Não repetir esta chamada: uma resposta perdida pode ter publicado.
            return chamar(f"{conta}/media_publish", token, {"creation_id": envio})["id"]
        if estado != "IN_PROGRESS":
            raise SystemExit(f"envio recusado: {estado}")
        time.sleep(espera)
    raise SystemExit("o Instagram não concluiu o processamento a tempo")


def main():
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--dia", required=True)
    a.add_argument("--imagem", required=True, help="link público do JPEG")
    a.add_argument("--raiz", type=Path, default=AQUI)
    a.add_argument("--ensaio", action="store_true")
    a = a.parse_args()
    datetime.strptime(a.dia, "%Y-%m-%d")
    arquivo = a.raiz / "publicados.json"
    registro = json.loads(arquivo.read_text()) if arquivo.exists() else {}
    if a.dia in registro:
        log(f"{a.dia} já publicada, nada a fazer")
        return
    legenda = (a.raiz / "cards" / f"{a.dia}.txt").read_text()
    conferir_imagem(a.imagem)
    log(f"imagem acessível: {a.imagem}")
    if a.ensaio or os.environ.get("PUBLICAR", "").strip().lower() != "sim":
        log("ENSAIO: nada foi publicado. Legenda que seria usada:")
        print(legenda)
        return
    token = os.environ.get("IG_TOKEN", "").strip()
    if not token:
        sys.exit("PUBLICAR=sim, mas o secret IG_TOKEN não existe")
    conta = os.environ.get("IG_USER_ID", "").strip()
    if not re.fullmatch(r"[0-9]+", conta):
        sys.exit("PUBLICAR=sim, mas a variável IG_USER_ID não traz o ID numérico da conta")
    if ja_publicada(a.dia, registro, conta, token):
        log(f"{a.dia} já consta na conta, nada a fazer")
        registro[a.dia] = "encontrada na conta"
    else:
        registro[a.dia] = publicar(a.imagem, legenda, conta, token)
        log(f"PUBLICADO: {registro[a.dia]}")
    arquivo.write_text(json.dumps(registro, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
