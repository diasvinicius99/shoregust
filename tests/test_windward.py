import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import card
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
        for conta in ("", "windwardscience"):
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
    AGORA = datetime(2026, 12, 30, 16, 10)

    def horas(self, vira=21, queda=4, vindo=350):
        t0 = datetime(2026, 12, 30, 16)
        return {t0 + timedelta(hours=k): {"dir": 170 if 16 + k >= vira else vindo, "vento": 20, "chuva": 0,
                                          "temp": 28 - (queda if 16 + k >= vira else 0)} for k in range(20)}

    def test_confirma_a_virada(self):
        v = satelite.virada(self.horas(), self.AGORA)
        self.assertEqual((v["hora"].hour, v["de"], v["para"]), (21, 28, 24))
        self.assertIsNone(satelite.virada(self.horas(queda=1), self.AGORA))
        self.assertIsNone(satelite.virada(self.horas(vindo=100), self.AGORA))
        self.assertIsNone(satelite.virada(self.horas(vira=99), self.AGORA))

    def test_exige_tres_cidades(self):
        with mock.patch.object(satelite, "ler", lambda b: b):
            bom, ruim = self.horas(), self.horas(vira=99)
            nomes = list(satelite.CIDADES)
            lista = satelite.escolher(dict.fromkeys(nomes, bom), self.AGORA)
            self.assertEqual([c["nome"] for c in lista], ["Torres", "Criciúma", "Florianópolis", "Curitiba"])
            with self.assertRaises(SystemExit):
                satelite.escolher(dict.fromkeys(nomes[:2], bom) | dict.fromkeys(nomes[2:], ruim), self.AGORA)

    def test_projecao(self):
        x, y = satelite.pixel(-25.50, -48.35)  # baía de Paranaguá, medida em (4375, 1305)
        self.assertLess(abs(x - 4375) + abs(y - 1305), 12)

    def test_silencio_antes_do_corte(self):
        cidades = [{"nome": n} for n in ("Torres", "Criciúma", "Curitiba")]
        x = satelite.np.frombuffer(satelite.som(cidades), "<i2").reshape(-1, 2) / 32768
        def nivel(a, b):
            return abs(x[int(a * satelite.TAXA):int(b * satelite.TAXA)]).max()
        self.assertLess(nivel(satelite.SILENCIO + .02, satelite.CORTE - .01), .001)
        self.assertGreater(nivel(satelite.CORTE, satelite.CORTE + .3), .5)


class Virada(unittest.TestCase):
    def test_criterio(self):
        casos = {(0, "Muitas nuvens"): "seco", (0, "Pancadas de chuva"): "pode pingar", (.4, "Poucas nuvens"): "pode pingar",
                 (3, "Muitas nuvens"): "pode pingar", (.9, "Chuva isolada"): "pode pingar",
                 (1, "Muitas nuvens com chuva"): "leva guarda-chuva"}
        for (mm, texto), esperado in casos.items():
            self.assertEqual(virada.resposta(mm, texto), esperado)

    def test_ultima_cidade_e_abertura(self):
        lista = [{"nome": n, "mm": mm, "resposta": r} for n, mm, r in
                 (("A", 0, "seco"), ("B", 5, "leva guarda-chuva"), ("C", .3, "pode pingar"))]
        ordem = virada.ordenar(lista)
        self.assertEqual([c["nome"] for c in ordem], ["A", "C", "B"])
        self.assertIn("ÚLTIMA", str(virada.abertura(ordem)))
        self.assertIn("VAI CHOVER", str(virada.abertura(ordem[:2])))

    def test_soma_das_22h_as_2h(self):
        inmet = {"4314902": {"31/12/2026": {"noite": {"resumo": "Chuva"}}}}
        b = previsao(horas=30, chuva=lambda h: 1 if 22 <= h <= 25 else 9)
        self.assertEqual(virada.avaliar("Porto Alegre", b, inmet)["mm"], 4)
        with self.assertRaises(SystemExit):
            virada.avaliar("Porto Alegre", b, {})

    def test_legendas(self):
        g = datetime(2026, 12, 30, 14, 18)
        cid = [{"nome": n, "hora": g, "de": 30, "para": 25} for n in ("X", "Y", "Z")]
        lst = [{"nome": "A", "mm": 0, "resposta": "seco"}]
        for linhas, maximo in ((satelite.legenda(cid, g), 3), (virada.legenda(lst, g), 4)):
            self.assertLessEqual(len(linhas), maximo)
            self.assertEqual(linhas[-1].count("#"), 5)
            self.assertNotRegex(linhas[-1], "flori")
            self.assertNotRegex(" ".join(linhas), "[\u2013\u2014]|tempestade|alerta|perigo")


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
