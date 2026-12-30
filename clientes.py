"""Leitura validada de clientes.toml."""
import re
import tomllib
from pathlib import Path

CAMPOS = {"slug": str, "nome": str, "ativo": bool}
SITE = "https://diasvinicius99.github.io/shoregust"


def carregar(arquivo=Path(__file__).resolve().parent / "clientes.toml"):
    """Lista de clientes. Recusa campos extras: o arquivo é público."""
    clientes = tomllib.loads(Path(arquivo).read_text()).get("cliente", [])
    vistos = set()
    for c in clientes:
        if set(c) != set(CAMPOS) or any(type(c[k]) is not t for k, t in CAMPOS.items()):
            raise SystemExit("clientes.toml: use somente slug, nome (textos) e ativo (true ou false)")
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", c["slug"]):
            raise SystemExit(f"slug inválido: {c['slug']}")
        if c["slug"] in vistos:
            raise SystemExit(f"slug repetido: {c['slug']}")
        vistos.add(c["slug"])
    return clientes


def endereco(slug):
    return f"{SITE}/p/{slug}/"
