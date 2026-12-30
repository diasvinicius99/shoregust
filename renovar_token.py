#!/usr/bin/env python3
"""Renova o token do Instagram e atualiza o secret IG_TOKEN do repositório.

uso: python3 renovar_token.py [--simular]

Lê a linha "instagram:" de ~/Documentos/tokens.txt. O token nunca é exibido.
O Instagram só renova tokens válidos com pelo menos 24 h de emissão.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

ARQUIVO = Path.home() / "Documentos/tokens.txt"
REPO = "diasvinicius99/shoregust"
LINHA = re.compile(r"^([ \t]*instagram:[ \t]*)(\S+)", re.M | re.I)


def log(m):
    print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


def renovar(token):
    url = "https://graph.instagram.com/refresh_access_token?" + urllib.parse.urlencode(
        {"grant_type": "ig_refresh_token", "access_token": token})
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"renovação recusada: HTTP {e.code}")
    except urllib.error.URLError:
        raise SystemExit("renovação falhou: sem conexão com graph.instagram.com")
    return d["access_token"], d["expires_in"]


def gravar(arquivo, texto):
    """Troca atômica, com leitura restrita ao dono."""
    real = Path(arquivo).resolve()
    fd, tmp = tempfile.mkstemp(dir=real.parent, prefix=".tokens-")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(texto)
        os.replace(tmp, real)
    except BaseException:
        os.unlink(tmp)
        raise


def main():
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--simular", action="store_true")
    a.add_argument("--arquivo", type=Path, default=ARQUIVO)
    a = a.parse_args()
    texto = a.arquivo.read_text()
    achados = LINHA.findall(texto)
    if len(achados) != 1:
        raise SystemExit(f'esperada uma linha "instagram:" em {a.arquivo}, encontradas {len(achados)}')
    if not shutil.which("gh"):
        raise SystemExit("gh não encontrado")
    if a.simular:
        log(f"SIMULAÇÃO: linha encontrada; renovaria o token e atualizaria IG_TOKEN em {REPO}")
        return
    novo, segundos = renovar(achados[0][1])
    gravar(a.arquivo, LINHA.sub(lambda m: m[1] + novo, texto))
    log(f"token renovado, válido por {segundos // 86400} dias; arquivo atualizado")
    r = subprocess.run(["gh", "secret", "set", "IG_TOKEN", "--repo", REPO], input=novo, text=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if r.returncode:
        raise SystemExit("arquivo atualizado, mas o gh não gravou o secret IG_TOKEN")
    log("secret IG_TOKEN atualizado")


if __name__ == "__main__":
    main()
