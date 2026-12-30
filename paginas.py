#!/usr/bin/env python3
"""Gera a página de cada hospedagem ativa em site/p/SLUG/index.html.

uso: python3 paginas.py [--destino site]

Lê saida/previsao.json. Sem previsão válida, gera a página com aviso.
Usa somente a biblioteca padrão, para funcionar mesmo se o card falhar.
"""
import argparse
import json
from datetime import datetime
from html import escape
from pathlib import Path

from clientes import carregar

AQUI = Path(__file__).resolve().parent
IMA = "https://balneabilidade.ima.sc.gov.br/"
DEFESA = "https://defesacivil.sc.gov.br/"

TEXTOS = {
    "pt": {
        "setores": ["norte", "nordeste", "leste", "sudeste", "sul", "sudoeste", "oeste", "noroeste"],
        "semana": ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"],
        "hoje": "Hoje", "amanha": "Amanhã", "subtitulo": "Vento e praia em Florianópolis",
        "vento": "Vento {s} até {v} km/h", "pico": "Mais forte às {h}h. Máxima de {t} °C. Chuva no dia: {c} mm.",
        "variavel": "A direção varia ao longo do dia.",
        "abrigadas": "Mais abrigadas", "expostas": "Mais expostas", "lateral": "lateral",
        "horas": "Vento hora a hora (km/h)",
        "seguranca": "Segurança no mar",
        "seg": ["Praia abrigada tem vento de terra, que leva boias, pranchas e infláveis para fora.",
                "Abrigo do vento não garante mar calmo: ondas e correntes podem ser fortes.",
                "Entre perto de um posto de guarda-vidas e respeite as bandeiras. Emergência: 193."],
        "ima": "Ver a balneabilidade no site do IMA",
        "gerado": "Previsão para {d}. Atualizada em {g}. Pode mudar.",
        "credito": "Dados: MET Norway (CC BY 4.0), adaptados.",
        "velha_t": "Previsão indisponível",
        "velha": "A previsão de hoje não foi atualizada. Para não mostrar dados antigos, esta página ficou sem previsão.",
        "trava_t": "Tempo severo previsto",
        "trava": "Há previsão de vento ou chuva forte para {d}. Não há recomendação de praia para essa data.",
        "defesa": "Consulte os avisos da Defesa Civil", "fone": "Defesa Civil: 199. Bombeiros: 193.",
    },
    "es": {
        "setores": ["norte", "noreste", "este", "sureste", "sur", "suroeste", "oeste", "noroeste"],
        "semana": ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"],
        "hoje": "Hoy", "amanha": "Mañana", "subtitulo": "Viento y playa en Florianópolis",
        "vento": "Viento del {s}, hasta {v} km/h", "pico": "Más fuerte a las {h} h. Máxima de {t} °C. Lluvia en el día: {c} mm.",
        "variavel": "La dirección varía a lo largo del día.",
        "abrigadas": "Más protegidas", "expostas": "Más expuestas", "lateral": "lateral",
        "horas": "Viento hora por hora (km/h)",
        "seguranca": "Seguridad en el mar",
        "seg": ["En una playa protegida el viento sopla desde tierra y lleva flotadores, tablas e inflables mar adentro.",
                "Estar protegida del viento no garantiza mar calmo: puede haber olas y corrientes fuertes.",
                "Entre cerca de un puesto de guardavidas y respete las banderas. Emergencias: 193."],
        "ima": "Ver la calidad del agua en el sitio del IMA (en portugués)",
        "gerado": "Pronóstico para el {d}. Actualizado el {g}. Puede cambiar.",
        "credito": "Datos: MET Norway (CC BY 4.0), adaptados.",
        "velha_t": "Pronóstico no disponible",
        "velha": "El pronóstico de hoy no se actualizó. Para no mostrar datos antiguos, esta página quedó sin pronóstico.",
        "trava_t": "Tiempo severo previsto",
        "trava": "Se prevé viento o lluvia fuerte para el {d}. No hay recomendación de playa para esa fecha.",
        "defesa": "Consulte los avisos de Defensa Civil (en portugués)", "fone": "Defensa Civil: 199. Bomberos: 193.",
    },
    "en": {
        "setores": ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"],
        "semana": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
        "hoje": "Today", "amanha": "Tomorrow", "subtitulo": "Wind and beaches in Florianópolis",
        "vento": "Wind from the {s}, up to {v} km/h", "pico": "Strongest at {h}:00. High of {t} °C. Rain during the day: {c} mm.",
        "variavel": "The direction changes during the day.",
        "abrigadas": "Most sheltered", "expostas": "Most exposed", "lateral": "side wind",
        "horas": "Hourly wind (km/h)",
        "seguranca": "Safety at sea",
        "seg": ["At a sheltered beach the wind blows off the land and carries floats, boards and inflatables out to sea.",
                "Shelter from the wind does not mean calm water: waves and currents can be strong.",
                "Swim near a lifeguard post and follow the flags. Emergency: 193."],
        "ima": "Check water quality on the IMA website (in Portuguese)",
        "gerado": "Forecast for {d}. Updated on {g}. Subject to change.",
        "credito": "Data: MET Norway (CC BY 4.0), adapted.",
        "velha_t": "Forecast unavailable",
        "velha": "Today's forecast was not updated. To avoid showing old data, this page has no forecast.",
        "trava_t": "Severe weather expected",
        "trava": "Strong wind or heavy rain is forecast for {d}. There is no beach recommendation for that date.",
        "defesa": "Check Civil Defense warnings (in Portuguese)", "fone": "Civil Defense: 199. Fire and rescue: 193.",
    },
}
MESES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

CSS = """
*{box-sizing:border-box}body{margin:0;background:#FBF4E6;color:#0B3954;font:17px/1.45 system-ui,sans-serif}
header{background:#0B3954;color:#fff;padding:20px 20px 24px}main,header>div{max-width:560px;margin:auto}
main{padding:20px}h1{font-size:1.15rem;margin:0;color:#F4C95D;overflow-wrap:anywhere}h2{font-size:1.9rem;line-height:1.15;margin:.2em 0 .3em}
h3{font-size:1.05rem;margin:0 0 .4em}p{margin:.3em 0}.sub{color:#D6E6EE}nav{float:right;margin:-8px -8px 0 12px}
nav button{font:600 15px system-ui,sans-serif;min-width:44px;min-height:44px;background:none;color:#fff;border:0;border-bottom:3px solid transparent}
nav button[aria-pressed=true]{border-color:#F4C95D}
.dois{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-bottom:24px}ul{margin:0;padding:0;list-style:none}
.dois li{font-weight:600;padding:3px 0}.dois small{font-weight:400;color:#52697A}.a h3{color:#06656F}.e h3{color:#B4364A}
.h{display:flex;gap:4px;align-items:flex-end;margin:0 0 24px;padding:0;text-align:center;font-size:.75rem}
.h li{flex:1}.h b{display:block}.h i{display:block;background:#087E8B;border-radius:3px 3px 0 0;margin-bottom:4px}.h .p i{background:#D1495B}
.cx{background:#F4C95D;margin-top:20px;border-radius:12px;padding:16px;margin-bottom:20px}.cx li{margin:.4em 0}
.bt{display:block;background:#0B3954;color:#fff;padding:14px 16px;border-radius:12px;text-align:center;font-weight:600;margin:14px 0}
footer{font-size:.85rem;color:#52697A}
[data-l]{display:none}html[lang=pt] [data-l=pt],html[lang=es] [data-l=es],html[lang=en] [data-l=en]{display:block}
.atual{display:none}.valida .atual{display:block}.valida .velha{display:none}
"""

# A previsão começa oculta; só aparece se a data for hoje ou amanhã em Brasília.
JS = """
(function(){var r=document.documentElement,ls=['pt','es','en'];
function idioma(l){r.lang=l;document.querySelectorAll('nav button').forEach(function(b){b.setAttribute('aria-pressed',b.value===l)})}
var n=(navigator.language||'pt').slice(0,2),g;try{g=localStorage.getItem('idioma')}catch(e){}
idioma(ls.indexOf(g)>=0?g:ls.indexOf(n)>=0?n:'en');
document.querySelectorAll('nav button').forEach(function(b){b.onclick=function(){idioma(b.value);try{localStorage.setItem('idioma',b.value)}catch(e){}}});
function dia(ms){var p={};new Intl.DateTimeFormat('en-US',{timeZone:'America/Sao_Paulo',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date(ms)).forEach(function(x){p[x.type]=x.value});return p.year+'-'+p.month+'-'+p.day}
function conferir(){var d=document.body.dataset.dia,h=dia(Date.now()),a=dia(Date.now()+864e5),q=d===h?'hoje':d===a?'amanha':'';
document.body.classList.toggle('valida',!!q);
if(q)document.querySelectorAll('[data-hoje]').forEach(function(e){e.textContent=e.dataset[q]})}
conferir();setInterval(conferir,60000);document.addEventListener('visibilitychange',conferir);window.addEventListener('pageshow',conferir)})();
"""


def data_extenso(d, idioma):
    t = TEXTOS[idioma]["semana"][d.weekday()]
    return f"{t}, {d.day} {MESES[d.month - 1]} {d.year}" if idioma == "en" else f"{t}, {d:%d/%m/%Y}"


def praias(lista, t):
    return "".join(f"<li>{escape(p)}" + (f" <small>({t['lateral']})</small>" if c == "lateral" else "") + "</li>"
                   for p, c in lista)


def aviso(titulo, texto, t):
    return (f'<h2>{titulo}</h2><p>{texto}</p>'
            f'<a class="bt" href="{DEFESA}" rel="noopener">{t["defesa"]}</a><p>{t["fone"]}</p>')


def blocos(r, idioma):
    """Cabeçalho e corpo de um idioma, conforme o estado da previsão."""
    t = TEXTOS[idioma]
    velha = f'<div class="velha">{aviso(t["velha_t"], t["velha"], t)}</div>'
    seguranca = (f'<section class="cx"><h3>{t["seguranca"]}</h3><ul>'
                 + "".join(f"<li>{s}</li>" for s in t["seg"]) + "</ul></section>"
                 f'<a class="bt" href="{IMA}" rel="noopener">{t["ima"]}</a>')
    if r["estado"] == "falha":
        return "", velha + seguranca, ""
    d = data_extenso(datetime.strptime(r["dia"], "%Y-%m-%d"), idioma)
    g = datetime.strptime(r["gerado"], "%Y-%m-%d %H:%M")
    gerado = f"{g.day} {MESES[g.month - 1]}, {g:%H:%M}" if idioma == "en" else f"{g:%d/%m, %H:%M}"
    quando = f'<p><b data-hoje="{t["hoje"]}" data-amanha="{t["amanha"]}"></b> · {d}</p>'
    rodape = f'<p class="atual">{t["gerado"].format(d=d, g=gerado)}</p><p>{t["credito"]}</p>'
    if r["estado"] == "trava":
        corpo = f'<div class="atual">{quando}{aviso(t["trava_t"], t["trava"].format(d=d), t)}</div>'
        return "", corpo + velha + seguranca, rodape
    chuva = f"{r['chuva']:.1f}" if idioma == "en" else f"{r['chuva']:.1f}".replace(".", ",")
    topo = (f'<div class="atual">{quando}<h2>{t["vento"].format(s=t["setores"][r["setor"]], v=r["pico"])}</h2>'
            f'<p class="sub">{t["pico"].format(h=r["hora_pico"], t=r["maxima"], c=chuva)}'
            + (f' {t["variavel"]}' if r["variavel"] else "") + "</p></div>")
    escala = max(r["pico"], 30)
    barras = "".join(f'<li{" class=p" if h == r["hora_pico"] else ""}><b>{v}</b>'
                     f'<i style="height:{max(round(90 * v / escala), 2)}px"></i>{h}h</li>' for h, v in r["horas"])
    corpo = (f'<div class="atual"><div class="dois"><section class="a"><h3>{t["abrigadas"]}</h3>'
             f'<ul>{praias(r["abrigadas"], t)}</ul></section><section class="e"><h3>{t["expostas"]}</h3>'
             f'<ul>{praias(r["expostas"], t)}</ul></section></div>'
             f'<h3>{t["horas"]}</h3><ul class="h">{barras}</ul></div>')
    return topo, corpo + velha + seguranca, rodape


def pagina(cliente, r):
    nome = escape(cliente["nome"])
    partes = {i: blocos(r, i) for i in TEXTOS}
    def junta(n, tag="div"):
        return "".join(f'<{tag} data-l="{i}">{p[n]}</{tag}>' for i, p in partes.items())
    subtitulo = "".join(f'<p data-l="{i}" class="sub">{t["subtitulo"]}</p>' for i, t in TEXTOS.items())
    botoes = "".join(f'<button type="button" value="{i}" lang="{i}" aria-pressed="{str(i == "pt").lower()}">'
                     f'{i.upper()}</button>' for i in TEXTOS)
    return (f'<!DOCTYPE html>\n<html lang="pt"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="robots" content="noindex,nofollow"><title>{nome} · WINDWARD</title>'
            f'<style>{CSS}</style></head><body data-dia="{r.get("dia", "")}">'
            f'<header><div><nav aria-label="Idioma, Language">{botoes}</nav><h1>{nome}</h1>{subtitulo}{junta(0)}</div></header>'
            f'<main>{junta(1)}<footer>{junta(2)}<p>WINDWARD · '
            f'<a href="https://www.instagram.com/windwardscience/" rel="noopener">@windwardscience</a></p></footer></main>'
            f'<script>{JS}</script></body></html>\n')


def ler_previsao(arquivo):
    try:
        r = json.loads(Path(arquivo).read_text())
        return r if r["estado"] in ("ok", "trava") else {"estado": "falha"}
    except (OSError, ValueError, KeyError, TypeError):
        return {"estado": "falha"}


def main():
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--destino", type=Path, default=AQUI / "site")
    a.add_argument("--previsao", type=Path, default=AQUI / "saida" / "previsao.json")
    a = a.parse_args()
    r = ler_previsao(a.previsao)
    print(f"[{datetime.now():%H:%M:%S}] estado da previsão: {r['estado']}", flush=True)
    a.destino.mkdir(parents=True, exist_ok=True)
    (a.destino / "index.html").write_text(
        '<!DOCTYPE html><html lang="pt"><meta charset="utf-8"><meta name="robots" content="noindex">'
        '<title>WINDWARD</title><p><a href="https://www.instagram.com/windwardscience/">@windwardscience</a></p></html>\n')
    for c in carregar():
        if not c["ativo"]:
            continue
        pasta = a.destino / "p" / c["slug"]
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / "index.html").write_text(pagina(c, r))
        print(f"[{datetime.now():%H:%M:%S}] página: p/{c['slug']}/", flush=True)


if __name__ == "__main__":
    main()
