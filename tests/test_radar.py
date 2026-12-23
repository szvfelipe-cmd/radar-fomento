import tempfile
import types
import unittest
from datetime import datetime
from pathlib import Path

from radar import armazenamento
from radar.capturar import conferir_quantidade, executar
from radar.conectores import finep
from radar.deduplicar import juntar, marcar_parecidos
from radar.modelo import atualizar_status, novo_registro
from radar.util import BRASILIA, normalizar_url

AGORA = datetime(2026, 12, 23, 12, 0, tzinfo=BRASILIA)


def reg(**v):
    base = dict(orgao="X", titulo="Edital A", link_publico="https://x.br/a",
                id_fonte="1", data_publicacao="2026-12-01", prazo="2027-01-10",
                situacao_fonte="aberta", modalidade="chamada com prazo")
    r = novo_registro(**{**base, **v})
    atualizar_status(r, AGORA)
    return r


class Status(unittest.TestCase):
    def test_prazo_vence_situacao_do_site(self):
        self.assertEqual(reg(prazo="2026-12-22")["status"], "encerrado")

    def test_hora_do_prazo(self):
        self.assertEqual(reg(prazo="2026-12-23", prazo_hora="11:00")["status"], "encerrado")
        self.assertEqual(reg(prazo="2026-12-23", prazo_hora="13:00")["status"], "aberto")
        self.assertEqual(reg(prazo="2026-12-23")["status"], "aberto")

    def test_sem_prazo(self):
        antigo = reg(prazo=None, data_publicacao="2015-10-13")
        self.assertEqual(antigo["status"], "encerrado")
        self.assertTrue(antigo["conferir"])
        self.assertEqual(reg(prazo=None)["status"], "aberto")
        continuo = reg(prazo=None, data_publicacao="2015-10-13", modalidade="fluxo contínuo")
        self.assertEqual(continuo["status"], "aberto")


class Deduplicacao(unittest.TestCase):
    def test_mesma_captura_duas_vezes(self):
        g, t = [], {}
        juntar(g, t, [reg()], AGORA)
        c = juntar(g, t, [reg()], AGORA)
        self.assertEqual((len(g), c["novos"], c["alterados"]), (1, 0, 0))

    def test_titulo_corrigido_e_prazo_prorrogado(self):
        g, t = [], {}
        juntar(g, t, [reg()], AGORA)
        g[0]["resumo"] = "feito pela IA"
        chave = g[0]["chave"]
        juntar(g, t, [reg(titulo="Edital A corrigido", prazo="2027-02-10")], AGORA)
        self.assertEqual(len(g), 1)
        self.assertEqual((g[0]["chave"], g[0]["resumo"]), (chave, "feito pela IA"))
        self.assertEqual(g[0]["titulo"], "Edital A corrigido")
        self.assertEqual(g[0]["historico_prazo"][0]["para"], "2027-02-10")

    def test_mesmo_titulo_outra_edicao(self):
        g, t = [], {}
        outra = reg(id_fonte="2", data_publicacao="2026-06-01")
        repetida = reg(id_fonte="3")
        c = juntar(g, t, [reg(), outra, repetida], AGORA)
        self.assertEqual((len(g), len(t), c["duplicados"]), (2, 2, 1))

    def test_parecidos(self):
        a = reg(titulo="Mais Inovação Brasil Transformação Mineral")
        b = reg(titulo="Mais Inovação Brasil - Transformações Mineral")
        c = reg(titulo="Mais Inovação Brasil Transformação Mineral 2")
        marcar_parecidos([a, b, c])
        self.assertEqual(b["possivel_duplicata"], a["chave"])
        self.assertIsNone(c["possivel_duplicata"])

    def test_url(self):
        self.assertEqual(normalizar_url("https://X.br/a?utm_source=z&id=3#t"), "https://x.br/a?id=3")


class Finep(unittest.TestCase):
    def test_converter(self):
        r = finep.converter({
            "id": 7, "titulo": "Tecnova 05/2022", "descricaoRawText": "Subvenção Econômica",
            "prazoProposto": "2026-11-30T18:00:00.000Z",
            "dataDePublicacao": "2026-02-06T00:00:00.000Z",
            "situacao": {"key": "aberta"}, "regiao": {"key": "", "name": ""},
            "publicoAlvo": [{"key": "empresa1"}, {"key": "empresa2"}, {"key": "ict"}],
        })
        self.assertEqual((r["prazo"], r["prazo_hora"]), ("2026-11-30", "18:00"))
        self.assertEqual((r["codigo_edital"], r["tipo_apoio"]), ("05/2022", "subvenção"))
        self.assertEqual(r["publico"], ["ICT", "empresa"])
        self.assertEqual(r["link_publico"], "https://www.finep.gov.br/e/chamada-publica/222684/7")


class Falhas(unittest.TestCase):
    def test_quantidade(self):
        for quantidade, anterior in ((0, None), (40, 100)):
            with self.assertRaises(RuntimeError):
                conferir_quantidade(quantidade, anterior)
        conferir_quantidade(60, 100)

    def test_fonte_com_erro_nao_para_as_outras_nem_apaga_dados(self):
        def quebrada():
            raise ConnectionError("fora do ar")

        fontes = {"boa": lambda: [reg()], "ruim": lambda: [reg(orgao="Y")]}
        with tempfile.TemporaryDirectory() as d:
            def rodar():
                return executar(["ruim", "boa"], Path(d),
                                lambda n: types.SimpleNamespace(capturar=fontes[n]))
            self.assertEqual(rodar(), [])
            fontes["ruim"] = quebrada
            self.assertEqual(rodar(), ["ruim"])
            self.assertEqual(len(armazenamento.ler("editais.json", [], Path(d))), 2)
            estado = armazenamento.ler("estado.json", {}, Path(d))
            self.assertIn("fora do ar", estado["ruim"]["erro"])


if __name__ == "__main__":
    unittest.main()
