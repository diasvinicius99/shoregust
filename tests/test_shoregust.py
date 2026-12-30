import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import card
import card_reserva
import clientes
import paginas
import praias
import publicar
import qr
import reel
import renovar_token
import satelite
import virada

DIA = "2026-12-31"


def previsao(vento=5.0, direcao=180.0, chuva=0.1, horas=24):
    """Resposta sintética da MET Norway, a partir da 0h de Brasília."""
    t0 = datetime(2026, 12, 31, 3, tzinfo=timezone.utc)
    f = lambda v, h: v(h) if callable(v) else v
    return {"properties": {"timeseries": [
        {"time": f"{t0 + timedelta(hours=h):%Y-%m-%dT%H:%M:%SZ}", "data": {
            "instant": {"details": {"air_temperature": 20 + h / 4, "wind_from_direction": f(direcao, h),
                                    "wind_speed": f(vento, h)}},
            "next_1_hours": {"details": {"precipitation_amount": f(chuva, h)}}}}
        for h in range(horas)]}}


def resumo(**k):
    return card.resumir(card.ler(previsao(**k)), DIA)


class Praias(unittest.TestCase):
    def test_limites_das_classes(self):
        self.assertEqual(len(praias.PRAIAS), 19)
        self.assertEqual(praias.classe("Pântano do Sul", 180), "exposta")
        self.assertEqual(praias.classe("Pântano do Sul", 120), "exposta")
        self.assertEqual(praias.classe("Pântano do Sul", 119), "lateral")
        self.assertEqual(praias.classe("Pântano do Sul", 60), "abrigada")
        self.assertEqual(praias.classe("Pântano do Sul", 61), "lateral")

    def test_diferenca_cruza_o_norte(self):
        self.assertEqual(praias.diferenca("Jurerê", 350), 14)

    def test_setores(self):
        self.assertEqual([praias.setor(g) for g in (0, 359, 22.5, 180, 337.4)], [0, 0, 1, 4, 7])


class Card(unittest.TestCase):
    def test_resumo_em_hora_de_brasilia(self):
        r = resumo(vento=lambda h: 10 if h == 16 else 5)
        self.assertEqual((r["pico"], r["hora_pico"], r["setor"], r["estado"]), (36, 16, 4, "ok"))
        self.assertEqual([h for h, _ in r["horas"]], list(range(8, 20)))
        self.assertEqual((len(r["abrigadas"]), len(r["expostas"])), (4, 3))
        self.assertEqual(r["chuva"], 2.4)

    def test_media_vetorial_no_norte(self):
        r = resumo(direcao=lambda h: 350 if h % 2 else 10)
        self.assertEqual(r["setor"], 0)
        self.assertFalse(r["variavel"])

    def test_direcao_variavel(self):
        self.assertTrue(resumo(direcao=lambda h: 0 if h < 14 else 180)["variavel"])

    def test_trava(self):
        self.assertEqual(resumo(vento=45 / 3.6)["estado"], "trava")
        self.assertEqual(resumo(vento=44 / 3.6)["estado"], "ok")
        self.assertEqual(resumo(chuva=lambda h: 50 if h == 2 else 0)["estado"], "trava")
        self.assertEqual(resumo(chuva=lambda h: 49 if h == 2 else 0)["estado"], "ok")
        self.assertEqual(resumo(vento=lambda h: 13 if h == 22 else 5)["estado"], "trava")

    def test_hashtags(self):
        fixas = "#florianopolis #praiasdefloripa #previsaodotempo"
        self.assertEqual(card.etiqueta("Pântano do Sul"), "#pantanodosul")
        self.assertEqual(card.hashtags(resumo(direcao=167)), fixas + " #canasvieiras #lagoinhadonorte")
        casos = {0: "#praia #vento", 1: "#mole #praia", 2: "#mole #acores"}
        for n, fim in casos.items():
            lista = [("Mole", "abrigada"), ("Açores", "abrigada")][:n] + [("Brava", "lateral")] * (4 - n)
            self.assertEqual(card.hashtags({"abrigadas": lista}), f"{fixas} {fim}")
        self.assertTrue(card.legenda(resumo()).endswith(card.hashtags(resumo()) + "\n"))

    def test_previsao_incompleta(self):
        with self.assertRaises(SystemExit):
            resumo(horas=20)

    def executar(self, raiz, bruto):
        (raiz / "p.json").write_text(json.dumps(bruto))
        args = ["card.py", "--json", str(raiz / "p.json"), "--dia", DIA, "--raiz", str(raiz)]
        with mock.patch.object(sys, "argv", args), mock.patch.dict(os.environ), \
                contextlib.redirect_stdout(io.StringIO()):
            os.environ.pop("GITHUB_OUTPUT", None)
            card.main()

    def test_arquivos_do_card(self):
        with tempfile.TemporaryDirectory() as t:
            raiz = Path(t)
            self.executar(raiz, previsao())
            with card.Image.open(raiz / "cards" / f"{DIA}.jpg") as im:
                self.assertEqual((im.size, im.format), ((1080, 1350), "JPEG"))
            texto = (raiz / "cards" / f"{DIA}.txt").read_text()
            self.assertIn(card.CREDITO, texto)
            self.assertIn("31/12/2026", texto.split("\n")[0])
            self.assertNotRegex(texto, "[\u2013\u2014]")

    def test_trava_nao_gera_card(self):
        with tempfile.TemporaryDirectory() as t:
            raiz = Path(t)
            self.executar(raiz, previsao(vento=20))
            self.assertEqual(list((raiz / "cards").iterdir()), [])
            self.assertIn("72 km/h", (raiz / "saida/aviso.md").read_text())

    def test_falha_descarta_previsao_anterior(self):
        with tempfile.TemporaryDirectory() as t:
            raiz = Path(t)
            self.executar(raiz, previsao())
            with self.assertRaises(SystemExit):
                self.executar(raiz, previsao(horas=5))
            self.assertEqual(paginas.ler_previsao(raiz / "saida/previsao.json"), {"estado": "falha"})


class Publicar(unittest.TestCase):
    def executar(self, raiz, ambiente, *extra):
        args = ["publicar.py", "--dia", DIA, "--imagem", "https://x/i.jpg", "--raiz", str(raiz), *extra]
        with mock.patch.object(sys, "argv", args), mock.patch.dict(os.environ, ambiente), \
                mock.patch.object(publicar, "conferir_imagem"), \
                contextlib.redirect_stdout(io.StringIO()):
            publicar.main()

    def preparar(self, t):
        raiz = Path(t)
        (raiz / "cards").mkdir()
        (raiz / "cards" / f"{DIA}.txt").write_text("legenda 31/12/2026\n")
        return raiz

    def test_ensaio_e_o_padrao(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(publicar, "chamar") as api:
            raiz = self.preparar(t)
            self.executar(raiz, {"PUBLICAR": "", "IG_TOKEN": "x"})
            self.executar(raiz, {"PUBLICAR": "sim", "IG_TOKEN": "x"}, "--ensaio")
            api.assert_not_called()
            self.assertFalse((raiz / "publicados.json").exists())

    def test_publica_uma_vez(self):
        chamadas = []

        def api(caminho, token, dados=None, **consulta):
            chamadas.append(caminho)
            return {"1": {"username": "u"}, "1/media": {"id": "2"} if dados else {"data": []},
                    "2": {"status_code": "FINISHED"}, "1/media_publish": {"id": "3"}}[caminho]
        with tempfile.TemporaryDirectory() as t, mock.patch.object(publicar, "chamar", api):
            raiz = self.preparar(t)
            for _ in range(2):
                self.executar(raiz, {"PUBLICAR": "sim", "IG_TOKEN": "x", "IG_USER_ID": "1"})
            self.assertEqual(chamadas.count("1/media_publish"), 1)
            self.assertEqual(json.loads((raiz / "publicados.json").read_text()), {DIA: "3"})

    def test_exige_id_numerico_da_conta(self):
        self.assertTrue(publicar.API.startswith("https://graph.facebook.com/v"))
        for conta in ("", "shoregust"):
            with tempfile.TemporaryDirectory() as t, mock.patch.object(publicar, "chamar") as api:
                raiz = self.preparar(t)
                with self.assertRaises(SystemExit):
                    self.executar(raiz, {"PUBLICAR": "sim", "IG_TOKEN": "x", "IG_USER_ID": conta})
                api.assert_not_called()

    def test_reconhece_data_ja_na_conta(self):
        with mock.patch.object(publicar, "chamar", return_value={"data": [{"caption": "Vento: 31/12/2026\nx"}]}):
            self.assertTrue(publicar.ja_publicada(DIA, {}, "1", "x"))
            self.assertFalse(publicar.ja_publicada("2027-01-01", {}, "1", "x"))

    def test_erro_no_processamento(self):
        resp = [{"username": "u"}, {"id": "2"}, {"status_code": "ERROR"}]
        with mock.patch.object(publicar, "chamar", side_effect=resp), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            publicar.publicar("u", "l", "1", "x")


class Paginas(unittest.TestCase):
    CLIENTE = {"slug": "x", "nome": "Pousada <Sol> & Mar", "ativo": True}

    def test_pagina_valida(self):
        h = paginas.pagina(self.CLIENTE, resumo() | {"gerado": "2026-12-30 18:17"})
        for s in ("noindex", 'data-dia="2026-12-31"', "Pousada &lt;Sol&gt; &amp; Mar", "Vento sul", "Viento del sur",
                  "Wind from the south", paginas.IMA, "MET Norway (CC BY 4.0)", "31/12/2026", "Thursday, 31 Dec 2026"):
            self.assertIn(s, h)
        self.assertNotRegex(h, "[\u2013\u2014]")
        self.assertLess(len(h.encode()), 30000)

    def test_trava_e_falha_sem_previsao(self):
        trava = paginas.pagina(self.CLIENTE, resumo(vento=20) | {"gerado": "2026-12-30 18:17"})
        falha = paginas.pagina(self.CLIENTE, {"estado": "falha"})
        for h in (trava, falha):
            self.assertIn(paginas.DEFESA, h)
            self.assertNotIn("Mais abrigadas", h)
        self.assertIn("Tempo severo previsto", trava)
        self.assertIn("Previsão indisponível", falha)

    def test_idiomas_completos(self):
        chaves = {i: set(t) for i, t in paginas.TEXTOS.items()}
        self.assertEqual(chaves["pt"], chaves["es"])
        self.assertEqual(chaves["pt"], chaves["en"])


class Clientes(unittest.TestCase):
    def ler(self, texto):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "c.toml").write_text(texto)
            return clientes.carregar(Path(t) / "c.toml")

    def test_arquivo_do_repositorio(self):
        self.assertIn("pousada-exemplo", [c["slug"] for c in clientes.carregar()])

    def test_recusa_dado_extra_e_slug_invalido(self):
        base = '[[cliente]]\nslug="{}"\nnome="A"\nativo=true\n'
        self.assertEqual(len(self.ler(base.format("a-1"))), 1)
        for ruim in (base.format("a") + 'telefone="1"\n', base.format("../a"), base.format("a") * 2):
            with self.assertRaises(SystemExit):
                self.ler(ruim)


class Cartaz(unittest.TestCase):
    def test_tamanho_a5(self):
        for nome in ("Sol", "Pousada Residencial Recanto das Gaivotas da Armação"):
            self.assertEqual(qr.cartaz(nome, clientes.endereco("x")).size, (1748, 2480))


class Reels(unittest.TestCase):
    def roteiros(self):
        return {n: f(None) for n, f in reel.VIDEOS.items()}

    def test_formato_dos_roteiros(self):
        for nome, r in self.roteiros().items():
            self.assertTrue(8 <= r["duracao"] <= 12)
            telas = r["telas"]
            self.assertEqual((telas[0]["ini"], telas[-1]["fim"]), (0, r["duracao"]))
            for a, b in zip(telas, telas[1:]):
                self.assertEqual(a["fim"], b["ini"])
            for i, s in enumerate(telas):
                palavras = " ".join(x for x, _ in s["linhas"]).split()
                # Exceção: a abertura de "boia" é uma frase definida, com 9 palavras.
                self.assertLessEqual(len(palavras), 9 if (nome, i) == ("boia", 0) else 8, palavras)
            self.assertLessEqual(len(r["legenda"]), 4)
            self.assertLessEqual(r["legenda"][-1].count("#"), 5)
            self.assertNotRegex(str(r), "[\u2013\u2014]")

    def test_exemplos_do_vira_vento(self):
        telas = [[x for x, _ in s["linhas"]] for s in reel.vira_vento(None)["telas"]]
        self.assertEqual(telas[1], ["Nordeste:", "Jurerê, Ingleses: expostas", "Pântano do Sul: abrigada"])
        self.assertEqual(telas[2], ["Sul:", "Jurerê, Ingleses: abrigadas", "Pântano do Sul: exposta"])

    def test_texto_na_area_segura_e_ciclo_fechado(self):
        for r in self.roteiros().values():
            c = reel.Cena(r)
            liso = reel.Image.new("RGB", (reel.L, reel.A), reel.MAR)
            for k in range(len(r["telas"])):
                x0, y0, x1, y1 = reel.ImageChops.difference(liso, c.texto(liso, k, 1)).getbbox()
                self.assertTrue(x0 >= 60 and x1 <= 1020 and y0 >= 270 and y1 <= 1250, (x0, y0, x1, y1))
            self.assertEqual([c.opacidade(k, 0) for k in range(len(r["telas"]))][0], 1)
            quadros = [reel.np.asarray(c.quadro(k), int) for k in (c.n - 1, c.n, 1)]
            emenda, normal = abs(quadros[1] - quadros[0]).mean(), abs(quadros[2] - quadros[1]).mean()
            self.assertLess(emenda, 2.5 * normal + 1)


class Satelite(unittest.TestCase):
    def test_roteiro_emenda_e_so_mostra_observacao(self):
        self.assertTrue(7 <= satelite.T <= 9)
        with tempfile.TemporaryDirectory() as t:
            nomes = [f"2026364{h:02d}{m}0" for h in range(11, 17) for m in range(6)]
            for i, n in enumerate(nomes):
                satelite.Image.new("RGB", (1300, 2060), (40 + 5 * i,) * 3).save(Path(t) / f"{n}_3.jpg")
            f = satelite.Filme(t, nomes)
            n = round(satelite.T * satelite.FPS)
            a, b, c = (satelite.np.asarray(f.satelite(k / satelite.FPS - satelite.T, f.janela(k / satelite.FPS)), int)
                       for k in (n - 2, n - 1, n))
            self.assertLess(abs(c - b).mean(), 2.5 * abs(b - a).mean() + 1)
            self.assertEqual(f.instante(0) - f.instante(satelite.T - 1 / 30) < timedelta(minutes=10), True)
            self.assertGreaterEqual(f.instante(satelite.FIM), satelite.hora_imagem(nomes[0]))
            for k in range(0, n, 7):
                cx = f.janela(k / satelite.FPS)
                self.assertTrue(cx[0] >= 2500 and cx[1] >= 100 and cx[2] <= 5100 and cx[3] <= 4220, cx)
            self.assertEqual(f.quadro(0).size, (1080, 1920))
        self.assertEqual(len(satelite.som()), round(satelite.T * satelite.TAXA) * 4)


class Virada(unittest.TestCase):
    def test_criterio(self):
        casos = {(0, "Muitas nuvens"): "seco", (0, "Pancadas de chuva"): "pode pingar", (.4, "Poucas nuvens"): "pode pingar",
                 (3, "Muitas nuvens"): "pode pingar", (.9, "Chuva isolada"): "chuva fraca",
                 (1, "Muitas nuvens com chuva"): "leva guarda-chuva"}
        for (mm, texto), esperado in casos.items():
            self.assertEqual(virada.resposta(mm, texto), esperado)

    def cidade(self, nome, mm, inmet, *graus):
        av = [{"tipo": "Tempestade", "nivel": n, "grau": virada.NIVEIS[n], "ini": datetime(2026, 12, 31),
               "fim": datetime(2027, 1, 1, 23, 59)} for n in graus]
        return {"nome": nome, "mm": mm, "inmet": inmet, "resposta": virada.resposta(mm, inmet), "avisos": av, "outros": [],
                "temp": 22, "pico": 23}

    def test_ordem_unica_e_abertura(self):
        c = self.cidade
        lista = [c("H", 0, "Nublado", "Grande Perigo"), c("G", 9, "Chuva", "Perigo Potencial"), c("A", 5, "Chuva"),
                 c("I", 2, "Chuva", "Perigo"), c("B", 0, "Pancadas de chuva"), c("C", .3, "Nublado"),
                 c("D", 0, "Nublado"), c("E", 0, "Chuva isolada"), c("F", .3, "Chuva isolada")]
        ordem = virada.ordenar(lista)
        self.assertEqual("".join(x["nome"] for x in ordem), "DEBCFAGIH")
        self.assertIn("VAI CHOVER", str(virada.abertura(ordem)))
        self.assertIn("ÚLTIMA", str(virada.abertura(ordem[:6])))
        self.assertEqual(virada.entradas(ordem[4:8]), [1.8, 3.6, 5.4, 8.0, 10.6])
        self.assertEqual(virada.duracao(ordem[4:8]), 12.8)
        self.assertAlmostEqual(virada.duracao([lista[2]] * 8 + [lista[1]] * 2), 23.6)

    def test_so_chuva_e_tempestade_trocam_a_tela(self):
        a = [{"tipo": x} for x in ("Onda de Calor", "Chuvas Intensas", "Tempestade", "Acumulado de Chuva", "Baixa Umidade")]
        self.assertEqual([x["tipo"] for x in virada.na_tela(a)], ["Chuvas Intensas", "Tempestade", "Acumulado de Chuva"])

    def test_ritmo_e_emenda(self):
        lista = [self.cidade("Curitiba", .3, "Chuva"), self.cidade("Florianópolis", 0, "Nublado", "Perigo Potencial")]
        f = virada.Contagem(lista)
        n = round(f.T * 30)
        som = virada.np.frombuffer(virada.som(lista), "<i2")
        self.assertEqual(len(som), round(f.T * virada.TAXA) * 2)
        vistos = {}
        real = virada.escrever

        def espiar(im, linhas, y, dt=1, *a, **k):
            vistos.setdefault(q, []).append(dt)
            real(im, linhas, y, dt, *a, **k)
        with mock.patch.object(virada, "escrever", espiar):
            for q in (round(f.entra[0] * 30), round(f.entra[0] * 30) + 5):
                f.quadro(q)
        a, b = vistos.values()
        self.assertEqual(len(a), len(b))  # todos os textos já no primeiro quadro
        self.assertTrue(all(x >= .2 for x in b))  # entrada concluída em menos de 0,17 s
        liso = [virada.np.asarray(f.fundo("#1D4E89", "#07162B", k / 30), int) for k in (n - 1, n, n + 1)]
        self.assertLess(abs(liso[1] - liso[0]).mean(), 1.5 * abs(liso[2] - liso[1]).mean() + .5)

    def test_tela_com_e_sem_aviso(self):
        lista = [self.cidade("Curitiba", .3, "Chuva"), self.cidade("Florianópolis", 0, "Nublado", "Perigo Potencial")]
        textos = []
        real = virada.escrever

        def espiar(im, linhas, *a, **k):
            textos.extend(x for x, _ in linhas)
            real(im, linhas, *a, **k)
        filme = virada.Contagem(lista)
        with mock.patch.object(virada, "escrever", espiar):
            filme.quadro(round((filme.entra[1] - .1) * 30))
            sem, textos = textos, []
            filme.quadro(round((filme.entra[1] + .5) * 30))
            com, textos = textos, []
            filme.quadro(round((filme.T - .1) * 30))
        self.assertIn("CHUVA FRACA", sem)
        self.assertNotIn("TEM AVISO", sem)
        self.assertEqual(com, ["FLORIANÓPOLIS", "TEM AVISO", "DO INMET", "Tempestade", "Perigo Potencial",
                               "31/12 0h a 01/01 23h59"])
        self.assertIn("Avisos: avisos.inmet.gov.br", textos)

    def test_inmet_fora_do_ar(self):
        inmet = {c[2]: {"31/12/2026": {"noite": {"resumo": "Chuva"}}} for c in virada.CIDADES.values()}
        falhas = (OSError("fora do ar"), ValueError("html"), {}, [], {"hoje": None, "futuro": None},
                  {"hoje": [{}], "futuro": []})
        for falha in falhas:
            def baixar(url, contato=None):
                if url == virada.AVISOS:
                    if isinstance(falha, Exception):
                        raise falha
                    return falha
                return inmet if "inmet" in url else previsao(horas=30)
            with mock.patch.object(virada, "baixar", baixar), mock.patch.object(virada, "gravar") as gravar, \
                    mock.patch.object(virada, "concluir") as concluir, mock.patch.object(sys, "argv", ["v"]):
                with self.assertRaisesRegex(SystemExit, "não gerado"):
                    virada.main()
            gravar.assert_not_called()
            concluir.assert_not_called()

    def test_dado_por_cidade(self):
        inmet = {"4314902": {"31/12/2026": {"noite": {"resumo": "Chuva"}}}}
        c = virada.avaliar("Porto Alegre", previsao(horas=30, chuva=lambda h: {24: .4, 25: .1}.get(h, 0)), inmet)
        self.assertEqual(virada.dado(c), "0,5 mm, mais às 0h")
        c = virada.avaliar("Porto Alegre", previsao(horas=30, chuva=0), inmet)
        self.assertEqual(virada.dado(c), "26 °C à meia-noite")

    def test_textos_cabem_na_area_livre(self):
        liso = reel.Image.new("RGB", (1080, 1920), "#1C8C93")
        for texto in ("88,8 mm, mais às 22h", "LEVA GUARDA-CHUVA", "PODE PINGAR", "FLORIANÓPOLIS"):
            for dt in (0, .05, .1, .19, 1):
                im = liso.copy()
                virada.escrever(im, [(texto, "#FFFFFF")], 860, dt, 165)
                a = virada.np.asarray(im).min(axis=2) > 200
                self.assertLessEqual(a.any(axis=0).nonzero()[0].max(), 1016)

    def test_avisos_na_janela(self):
        def a(n, d, sev, i, f, cod, fim=False):
            return {"id_aviso": n, "descricao": d, "severidade": sev, "data_inicio": i[:10], "hora_inicio": i[11:],
                    "data_fim": f[:10], "hora_fim": f[11:], "encerrado": fim, "geocodes": cod}
        pp = "Perigo Potencial"
        onda = a(1, "Onda de Calor", "Grande Perigo", "2026-12-27 08:45", "2027-01-02 23:59", "3550308,4205407")
        r = virada.ler_avisos({"hoje": [
            onda, a(2, "Tempestade", "Perigo", "2026-12-30 09:00", "2026-12-30 23:59", "4314902")], "futuro": [
            onda, a(3, "Tempestade", pp, "2026-12-31 00:00", "2026-12-31 23:59", "4205407"),
            a(4, "Tempestade", pp, "2027-01-01 00:00", "2027-01-01 23:59", "4106902,4205407"),
            a(5, "Baixa Umidade", pp, "2026-12-31 10:00", "2026-12-31 22:00", "2611606"),
            a(6, "Tempestade", pp, "2026-12-31 10:00", "2027-01-01 22:00", "2927408", True)]})
        v = {n: [(x["tipo"], x["nivel"], virada.validade(x)) for x in l] for n, l in r.items() if l}
        calor = ("Onda de Calor", "Grande Perigo", "27/12 8h45 a 02/01 23h59")
        self.assertEqual(v, {"São Paulo": [calor], "Curitiba": [("Tempestade", pp, "01/01 0h a 01/01 23h59")],
                             "Florianópolis": [calor, ("Tempestade", pp, "31/12 0h a 01/01 23h59")]})

    def test_soma_das_22h_as_2h(self):
        inmet = {"4314902": {"31/12/2026": {"noite": {"resumo": "Chuva"}}}}
        b = previsao(horas=30, chuva=lambda h: 1 if 22 <= h <= 25 else 9)
        self.assertEqual(virada.avaliar("Porto Alegre", b, inmet)["mm"], 4)
        with self.assertRaises(SystemExit):
            virada.avaliar("Porto Alegre", b, {})

    def test_legendas(self):
        g = datetime(2026, 12, 30, 14, 18)
        lst = [self.cidade("A", 0, "Nublado"), self.cidade("B", 0, "Nublado", "Perigo")]
        for linhas, maximo in ((satelite.legenda(g, g), 3), (virada.legenda(lst, g), 4)):
            self.assertLessEqual(len(linhas), maximo)
            self.assertEqual(linhas[-1].count("#"), 5)
            self.assertNotRegex(linhas[-1], "flori")
            self.assertNotRegex(" ".join(linhas), "[\u2013\u2014]|tempestade|alerta|perigo")
        self.assertIn("Tempestade (Perigo) em B.", virada.legenda(lst, g)[1])


class Reserva(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.origem, local = Path(t.name) / "origem.git", Path(t.name) / "local"

        def git(*a, pasta=None):
            return subprocess.run(["git", *map(str, a)], cwd=pasta, check=True, capture_output=True, text=True).stdout
        self.git = git
        git("init", "-q", "--bare", "-b", "main", self.origem)
        git("clone", "-q", self.origem, local)
        (local / "cards").mkdir()
        (local / "cards" / "2026-12-30.jpg").write_text("x")
        # card.py de mentira: gera o arquivo, menos no dia da trava.
        (local / "card.py").write_text(
            "import sys\nd = sys.argv[2]\nif d != '2027-01-09':\n"
            "    [open(f'cards/{d}.{e}', 'w').write(d) for e in ('jpg', 'txt')]\n")
        git("checkout", "-qb", "main", pasta=local)
        git("add", "-A", pasta=local)
        git("-c", "user.name=T", "-c", "user.email=t@t", "commit", "-qm", "base", pasta=local)
        git("push", "-q", "origin", "main", pasta=local)
        for k in ("AUTHOR", "COMMITTER"):
            p = mock.patch.dict("os.environ", {f"GIT_{k}_NAME": "T", f"GIT_{k}_EMAIL": "t@t"})
            p.start()
            self.addCleanup(p.stop)

    def executar(self, dia, simular=False):
        real = subprocess.run

        def run(cmd, **k):
            if cmd[:2] == ["git", "config"] and len(cmd) == 3:
                return subprocess.CompletedProcess(cmd, 0, "T\n")
            return real(cmd, **k)
        with mock.patch.object(card_reserva.subprocess, "run", run), contextlib.redirect_stdout(io.StringIO()):
            return card_reserva.executar(dia, simular, f"file://{self.origem}")

    def arquivos(self):
        return self.git("ls-tree", "-r", "--name-only", "main", "cards", pasta=self.origem).split()

    def test_casos(self):
        self.assertEqual(self.executar("2026-12-30"), "existe")
        self.assertEqual(self.executar("2026-12-31", simular=True), "simulado")
        self.assertEqual(self.executar("2027-01-09"), "trava")
        self.assertEqual(self.arquivos(), ["cards/2026-12-30.jpg"])
        self.assertEqual(self.executar("2026-12-31"), "enviado")
        self.assertEqual(self.executar("2026-12-31"), "existe")
        self.assertEqual(self.arquivos(), ["cards/2026-12-30.jpg", "cards/2026-12-31.jpg", "cards/2026-12-31.txt"])


class Token(unittest.TestCase):
    def test_renova_so_a_linha_do_instagram(self):
        with tempfile.TemporaryDirectory() as t:
            arq = Path(t) / "tokens.txt"
            arq.write_text("outro: abc\ninstagram: velho\nfim: z\n")
            saida = io.StringIO()
            with mock.patch.object(sys, "argv", ["r", "--arquivo", str(arq)]), \
                    mock.patch.object(renovar_token, "renovar", return_value=("novo", 5184000)), \
                    mock.patch.object(renovar_token.shutil, "which", return_value="gh"), \
                    mock.patch.object(renovar_token.subprocess, "run") as run, contextlib.redirect_stdout(saida):
                run.return_value.returncode = 0
                renovar_token.main()
            self.assertEqual(arq.read_text(), "outro: abc\ninstagram: novo\nfim: z\n")
            self.assertEqual(arq.stat().st_mode & 0o777, 0o600)
            self.assertEqual(run.call_args.kwargs["input"], "novo")
            self.assertNotIn("novo", " ".join(run.call_args.args[0]) + saida.getvalue())


if __name__ == "__main__":
    unittest.main()
