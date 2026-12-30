#!/usr/bin/env python3
"""Plano B do card: gera e envia o card do dia seguinte se o GitHub Actions não o fez.

uso: python3 card_reserva.py [--dia AAAA-MM-DD] [--simular]

Trabalha em um clone temporário, sem tocar na cópia local. Não publica no Instagram
e não atualiza as páginas das hospedagens. Com --simular, não envia nada.
"""
import argparse
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from card import AQUI, BRT, log

REPO = "https://github.com/diasvinicius99/shoregust"


def rodar(*args, pasta=None, **k):
    return subprocess.run([str(a) for a in args], cwd=pasta, check=True, text=True, **k)


def existe(pasta, dia):
    r = subprocess.run(["git", "cat-file", "-e", f"origin/main:cards/{dia}.jpg"], cwd=pasta, capture_output=True)
    return r.returncode == 0


def executar(dia, simular, origem=REPO):
    with tempfile.TemporaryDirectory() as tmp:
        pasta = Path(tmp) / "repo"
        rodar("git", "clone", "-q", "--depth", 1, "--branch", "main", origem, pasta)
        if existe(pasta, dia):
            log(f"card de {dia} já existe no repositório, nada a fazer")
            return "existe"
        log(f"card de {dia} não existe no repositório")
        ambiente = {k: v for k, v in os.environ.items() if k != "GITHUB_OUTPUT"}
        ambiente.setdefault("CONTATO", f"{REPO}/issues")
        rodar(sys.executable, "card.py", "--dia", dia, pasta=pasta, env=ambiente)
        if not (pasta / "cards" / f"{dia}.jpg").exists():
            log("trava de tempo severo: nenhum card enviado")
            return "trava"
        for chave in ("user.name", "user.email"):
            valor = subprocess.run(["git", "config", chave], cwd=AQUI, capture_output=True, text=True).stdout.strip()
            if not valor:
                raise SystemExit(f"git sem {chave}: card não enviado")
            rodar("git", "config", chave, valor, pasta=pasta)
        rodar("git", "add", f"cards/{dia}.jpg", f"cards/{dia}.txt", pasta=pasta)
        rodar("git", "commit", "-qm", f"card: {dia}", pasta=pasta)
        if simular:
            rodar("git", "show", "--stat", "--format=%an | %s", pasta=pasta)
            log("SIMULAÇÃO: nada foi enviado")
            return "simulado"
        if subprocess.run(["git", "push", "-q", "origin", "main"], cwd=pasta).returncode:
            # O repositório mudou neste intervalo: refaz sobre a versão nova, se ainda faltar o card.
            rodar("git", "fetch", "-q", "origin", "main:refs/remotes/origin/main", pasta=pasta)
            if existe(pasta, dia):
                log("o card chegou ao repositório por outra via, nada a enviar")
                return "existe"
            raise SystemExit("envio recusado: nova tentativa em alguns minutos")
        log(f"card de {dia} enviado")
        return "enviado"


def main():
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--dia", default=f"{datetime.now(BRT) + timedelta(days=1):%Y-%m-%d}")
    a.add_argument("--simular", action="store_true")
    a = a.parse_args()
    datetime.strptime(a.dia, "%Y-%m-%d")
    try:
        executar(a.dia, a.simular)
    except subprocess.CalledProcessError as e:
        raise SystemExit(f"falhou: {' '.join(map(str, e.cmd[:3]))} (código {e.returncode})")


if __name__ == "__main__":
    main()
