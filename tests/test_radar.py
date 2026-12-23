import json
import tempfile
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from radar import armazenamento, confianca, credito, curadoria, edicao
from radar.capturar import conferir_quantidade, executar
from radar.conectores import bnb, cnpq, embrapii, fapesb, finep, senai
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

    def test_sem_prazo_nao_chuta(self):
        r = reg(prazo=None, modalidade=None)
        self.assertEqual(r["status"], "a confirmar")
        self.assertTrue(r["conferir"])
        self.assertEqual(reg(prazo=None, modalidade="fluxo contínuo")["status"], "aberto")
        self.assertEqual(reg(prazo=None, situacao_fonte="encerrada")["status"], "encerrado")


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

    def test_sumiu_do_site_fica_guardado(self):
        g, t = [], {}
        juntar(g, t, [reg(), reg(id_fonte="2", titulo="Outro")], AGORA)
        juntar(g, t, [reg()], AGORA)
        self.assertEqual([r["sumiu_em"] for r in g], [None, "2026-12-23"])
        juntar(g, t, [reg(), reg(id_fonte="2", titulo="Outro")], AGORA)
        self.assertIsNone(g[1]["sumiu_em"])

    def test_endereco_mudou(self):
        g, t = [], {}
        juntar(g, t, [reg()], AGORA)
        juntar(g, t, [reg(id_fonte="novo", link_publico="https://x.br/novo")], AGORA)
        self.assertEqual((len(g), g[0]["link_publico"]), (1, "https://x.br/novo"))

    def test_antigo_sem_prazo_nao_e_descartado(self):
        g = []
        juntar(g, {}, [reg(prazo=None, modalidade=None, data_publicacao="2015-10-13")], AGORA)
        self.assertEqual(len(g), 1)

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


    def test_avisa_quando_texto_e_api_discordam(self):
        texto = "Prazo para envio das propostas: 20/02/2026."
        self.assertTrue(finep._avisos(texto, "2026-08-31"))
        self.assertFalse(finep._avisos(texto, "2026-02-20"))


class Embrapii(unittest.TestCase):
    PAGINA = """<style>.chamadas-publicas-content p{}</style>
      <h1>Chamada Pública Unidades Embrapii nº 01/2026</h1>
      <script>{"datePublished":"2026-12-03T10:00:00"}</script>
      <div class="x chamadas-publicas-content"><p>Texto. %s</p><table>
      <tr><td>Atividade</td><td>Prazos</td></tr>
      <tr><td>Abertura do processo de seleção</td><td>02/12/2026</td></tr>
      <tr><td>Resultado da submissão</td><td>01/01/2027</td></tr>%s
      </table></div>"""
    LINHA = "<tr><td>Submissão da proposta (Etapa 1)</td><td>%s</td></tr>"

    def converter(self, linhas, texto=""):
        r = embrapii.converter("https://embrapii.org.br/chamadas-publicas/abc/",
                               (self.PAGINA % (texto, linhas)).encode())
        atualizar_status(r, AGORA)
        return r

    def test_primeira_etapa(self):
        r = self.converter(self.LINHA % "22/01/2027" + self.LINHA % "19/03/2027")
        self.assertEqual((r["prazo"], r["data_publicacao"]), ("2027-01-22", "2026-12-02"))
        self.assertEqual((r["status"], r["publico"], r["id_fonte"]), ("aberto", ["ICT"], "abc"))
        self.assertIn("22/01/2027", r["prazo_origem"])

    def test_sem_data_legivel_nao_inventa(self):
        for celula in ("A definir", "32/01/2027", "<s>22/01/2027</s>"):
            r = self.converter(self.LINHA % celula)
            self.assertEqual((r["prazo"], r["status"]), (None, "a confirmar"))

    def test_datas(self):
        for texto, certa in (
            ("De 18 de novembro 2026 a 12 de fevereiro 2027", "2027-02-12"),
            ("29/04 a 03/06/2026", "2026-06-03"),
            ("1º de março de 2027", "2027-03-01"),
        ):
            self.assertEqual(embrapii.ultima_data(texto), certa)

    def test_encerrada(self):
        r = self.converter(self.LINHA % "22/01/2027", "CHAMADA ENCERRADA")
        self.assertEqual(r["status"], "encerrado")
        self.assertTrue(r["conferir"])


class Fapesb(unittest.TestCase):
    def test_achar_prazo(self):
        for texto, certa in (
            ("Prazo para preenchimento da proposta Até 17h do dia 25/02/2027 "
             "Prazo para encaminhamento de documentos 26/02/2027", "2027-02-25"),
            ("Lançamento 15/12/2026 Data limite para envio de proposta 13/04/2027", "2027-04-13"),
            ("Inscrições de 01/03/2027 a 05/04/2027", "2027-04-05"),
            ("Envio de recurso administrativo até 17/03/2027", None),
            ("Submissão das propostas (a confirmar)", None),
            ("Início das inscrições 01/03/2027", None),
            ("Submissão das propostas completas (2ª fase) encerrou-se em 21/04/2026", None),
        ):
            self.assertEqual(fapesb.achar_prazo(texto)[0], certa, texto)

    def test_pagina_e_pdf_discordam(self):
        hoje, avisos = "2026-12-23", []
        self.assertEqual(fapesb.decidir_prazo(("2026-11-01", "a"), ("2027-01-10", "b"), hoje, avisos),
                         (None, None))
        self.assertEqual(len(avisos), 1)
        r = fapesb.decidir_prazo(("2027-02-01", "a"), ("2027-01-10", "b"), hoje, avisos)
        self.assertEqual(r[0], "2027-01-10")
        self.assertEqual(fapesb.decidir_prazo((None, None), ("2027-01-10", "b"), hoje, [])[1], "b")

    def test_data_de_inicio_com_ano_errado(self):
        self.assertEqual(fapesb._publicacao({"criado": "2025-05-20", "inicio": "2026-05-19"}),
                         "2025-05-20")


class Confianca(unittest.TestCase):
    HOJE = AGORA.date()

    def julgar(self, *textos, resultados=(), **campos):
        lugares = [(f"doc {i}", texto) for i, texto in enumerate(textos)]
        return confianca.avaliar(reg(**campos), lugares, self.HOJE, resultados)

    def test_confirma_no_segundo_lugar(self):
        selo = self.julgar("Término do prazo para envio da proposta (até às 18h) 10/01/2027 Resultado 02/04/2027")
        self.assertEqual((selo["confianca"], selo["hora_limite"]), ("confirmado", "18:00"))
        selo = self.julgar("As propostas poderão ser encaminhadas até a data limite de 10/01/2027, 17h00")
        self.assertEqual((selo["confianca"], selo["hora_limite"]), ("confirmado", "17:00"))

    def test_mesma_data_por_outro_motivo_nao_confirma(self):
        for texto in ("Envio das propostas até 05/01/2027 Divulgação do resultado 10/01/2027",
                      "Prazo para envio de recurso da proposta 10/01/2027", "Lei de 10/01/2027"):
            self.assertEqual(self.julgar(texto)["confianca"], "uma fonte só", texto)

    def test_data_posterior_pede_conferencia(self):
        self.assertEqual(self.julgar("Data limite para submissão das propostas 20/01/2027")["confianca"], "conferir")

    def test_intervalo_e_data_riscada(self):
        self.assertEqual(self.julgar("Submissão das propostas De 18 de novembro 2026 a 10 de janeiro 2027")["confianca"],
                         "confirmado")
        self.assertEqual(self.julgar("Data limite para submissão das propostas 01/12/2026 10/01/2027")["confianca"],
                         "confirmado")

    def test_cadastro_obrigatorio_vencido(self):
        selo = self.julgar("Término do prazo para envio do Cadastro na Plataforma 17/11/2026 "
                           "Término do prazo para envio da proposta 10/01/2027")
        self.assertEqual(selo["etapas_anteriores"][0]["data"], "2026-11-17")
        self.assertIn("já venceu", selo["alerta"])

    def test_sem_prazo(self):
        selo = self.julgar("nada", prazo=None, modalidade=None, resultados=["26/06/2026 Resultado final"])
        self.assertIn("Resultado final", selo["encerrado_prova"])
        selo = self.julgar("Envio das propostas até 20/12/2026", prazo=None, modalidade=None)
        self.assertEqual((selo["encerrado_prova"], selo["confianca"]), (None, "conferir"))

    def test_origem_nao_prova_a_si_mesma(self):
        r = reg(prazo_origem="Inscrições: 01/12/2026 a 10/01/2027")
        selo = confianca.verificar(r, "Inscrições: 01/12/2026 a 10/01/2027", None, self.HOJE,
                                   documentos=lambda r, s: ([], []))
        self.assertEqual(selo["confianca"], "uma fonte só")

    def test_prazo_novo_derruba_o_selo_e_site_fora_mantem(self):
        g, t = [], {}
        juntar(g, t, [reg()], AGORA)
        g[0]["confianca"] = "confirmado"
        juntar(g, t, [reg(prazo="2027-02-10")], AGORA)
        self.assertIsNone(g[0]["confianca"])

        def fora(*_):
            raise ConnectionError("fora do ar")
        with tempfile.TemporaryDirectory() as pasta:
            pasta = Path(pasta)
            futuro = {**g[0], "prazo": "2999-01-01", "confianca": "confirmado", "confianca_em": "2026-12-20"}
            armazenamento.gravar("editais.json", [futuro], pasta)
            with self.assertRaises(SystemExit):
                confianca.executar(pasta, fora, {})
            salvo = armazenamento.ler("editais.json", [], pasta)[0]
        self.assertEqual((salvo["confianca"], salvo["confianca_em"]), ("confirmado", "2026-12-20"))


class Curadoria(unittest.TestCase):
    def registro(self, **campos):
        r = novo_registro(texto="t", orgao="X", id_fonte="1", titulo="Chamada", prazo="2099-01-10",
                          link_publico="https://x.br")
        r.pop("_texto")
        return {**r, "status": "aberto", **campos}

    def test_ler_aplicar_e_completar(self):
        with tempfile.TemporaryDirectory() as pasta:
            pasta = Path(pasta)
            self.assertEqual(curadoria.completar([self.registro()], pasta), 1)
            arquivo = pasta / "curadoria.csv"
            texto = arquivo.read_text(encoding="utf-8-sig").replace("Chamada;;;;;", "Chamada;sim;Não;;Resumo;Ótimo")
            arquivo.write_bytes(texto.encode("cp1252"))  # como o Excel pode salvar
            self.assertEqual(curadoria.completar([self.registro(), self.registro(id_fonte="2")], pasta), 1)
            escolhas, problemas = curadoria.ler(pasta)
            self.assertEqual((len(escolhas), problemas), (2, []))
            r = self.registro(foco_industria=True)
            self.assertEqual(curadoria.aplicar([r], escolhas), ["X|2"])
            self.assertEqual((r["foco_industria"], r["resumo"], r["revisado"]), (False, "Resumo", True))
            arquivo.write_text(arquivo.read_text(encoding="utf-8-sig").replace(";sim;", ";talvez;"), encoding="utf-8")
            self.assertEqual(len(curadoria.ler(pasta)[1]), 1)

    def test_edicao(self):
        hoje = AGORA.date()
        dia = lambda n: (hoje + timedelta(days=n)).isoformat()
        rs = [self.registro(id_fonte="a", titulo="Alfa", prazo=dia(10), foco_industria=True),
              self.registro(id_fonte="b", titulo="Beta", prazo=dia(90)),
              self.registro(id_fonte="c", titulo="Vencida", prazo=dia(-1), foco_industria=True)]
        texto = edicao.montar(rs, {"X|b": {"destaque": True, "comentario": "Boa"}}, AGORA)
        destaques = texto.split("## Destaques")[1].split("## Fecha")[0]
        self.assertLess(destaques.index("Beta"), destaques.index("Alfa"))
        self.assertIn("Boa", destaques)
        self.assertNotIn("Vencida", texto)
        self.assertNotIn("Beta", texto.split("## Fecha")[1].split("## Bahia")[0])


class Bnb(unittest.TestCase):
    QUADRO = ("Publicação do Edital 11/12/2026 Cadastro das entidades e do representante legal, no Sistema "
              "Convênios Web 11/12/2026 a 05/02/2027 Cadastro e envio dos Projetos no Sistema Convênios Web "
              "11/12/2026 a 26/02/2027 Divulgação do resultado parcial 12/03/2027")

    def test_lista_e_prazo(self):
        url = "https://www.bnb.gov.br/e/-/asset_publisher/ABC/content/edital-x/1?_com_INSTANCE_ABC_assetEntryId=77&amp;z=1"
        item, = bnb.ler_lista(f'<ul><li class="list-group-item"><a href="{url}">Edital Fundeci 01/2026 – Teste</a>'
                              '<span class="label-item">Inscrições Abertas</span></li></ul>')
        self.assertEqual((item["id"], item["situacao"], item["ano"]), ("77", "aberta", 2026))
        r = bnb.converter(item, [("Edital.pdf", self.QUADRO)], ["Edital.pdf"])
        self.assertEqual((r["prazo"], r["data_publicacao"], r["codigo_edital"]),
                         ("2027-02-26", "2026-12-11", "01/2026"))
        selo = confianca.avaliar(r, [("doc", self.QUADRO)], AGORA.date())
        self.assertEqual([e["data"] for e in selo["etapas_anteriores"]], ["2027-02-05"])
        with self.assertRaises(RuntimeError):
            bnb.ler_lista("<html></html>")

    def test_data_depois_de_apos_nao_prova_prazo(self):
        self.assertEqual(confianca.ler_datas(
            "as submissões de propostas às FAPs devem ocorrer após o encerramento da chamada geral (13 de abril de 2027)"), [])


class Cnpq(unittest.TestCase):
    def pagina(self, corpo, titulo="Chamada CNPq Nº 7/2026 - Teste"):
        return BeautifulSoup(f'<div id="content"><h1>{titulo}</h1>{corpo}</div>', "html.parser")

    def ler(self, corpo, situacao=None):
        return cnpq.converter(cnpq.PASTAS + "chamadas-2026/chamada-no-07-2026/x",
                              self.pagina(corpo), situacao)

    def test_prazo_e_publicacao(self):
        r = self.ler("Publicado em 21/12/2026 10h Inscrições: 21 /12/2026 a 15/02/2027", "aberta")
        self.assertEqual((r["prazo"], r["data_publicacao"], r["codigo_edital"]),
                         ("2027-02-15", "2026-12-21", "07/2026"))
        self.assertEqual(self.ler("Inscrições: 30/06/26 a 30/09/26")["prazo"], "2026-09-30")

    def test_prazo_riscado_e_pagina_republicada(self):
        r = self.ler("Publicado em 16/10/2026 <s>Inscrições: 01/08/2026 a 01/09/2026</s>"
                     "Inscrições: 01/08/2026 a 05/09/2026")
        self.assertEqual((r["prazo"], r["data_publicacao"]), ("2026-09-05", None))

    def test_duas_rodadas_pedem_conferencia(self):
        r = self.ler("Inscrição primeira rodada: 01/02/2026 a 01/03/2026 "
                     "Inscrição segunda rodada: 01/12/2026 a 01/02/2027", "encerrada")
        atualizar_status(r, AGORA)
        self.assertEqual((r["prazo"], r["status"]), ("2027-02-01", "aberto"))
        self.assertTrue(r["conferir"])

    def test_sem_prazo_nao_inventa(self):
        r = self.ler("Inscrições abertas em 01/02/2027")
        self.assertIsNone(r["prazo"])
        self.assertTrue(r["avisos"])

    def test_procura_pelo_numero(self):
        base = cnpq.PASTAS + "chamadas-2026/chamada-no-"
        def baixar(url, opcional=False):
            if url == base + "02-2026":
                return BeautifulSoup(f'<h1>Nº 02</h1><div id="content-core"><a href="{url}/pag">x</a>'
                                     f'<a href="{url}/a.pdf/view">y</a></div>', "html.parser")
            if url == base + "03-2026":
                return BeautifulSoup("<h1>Conteúdo Restrito</h1>", "html.parser")
        with ThreadPoolExecutor(1) as fila:
            achadas = cnpq.procurar_numeros(baixar, fila, {base + "01-2026/p": {}}, 2026)
        self.assertEqual(achadas, {base + "02-2026/pag"})


class Senai(unittest.TestCase):
    CARTAO = """<h1>Chamada Regional</h1><div class="categoria-card"></div>
      <div id="chamadas-{aba}"><div class="card-chamada">
      <div class="card-header"><p>Lançamento: 28/11/2025</p><p>Inscrições: {datas}</p></div>
      <div class="card-body"><strong>Chamada X</strong></div>
      <div class="card-footer"><a href="{link}">Edital</a></div></div></div>"""

    def cartao(self, datas, aba="aberta", link="https://x.br/e.pdf"):
        html = self.CARTAO.format(datas=datas, aba=aba, link=link)
        [r] = senai.ler_cartoes("regional", senai.ler_pagina("regional", html))
        atualizar_status(r, datetime(2026, 12, 23, 12, tzinfo=BRASILIA))
        return r

    def test_cartoes(self):
        self.assertEqual(self.cartao("28/11/2025 a 16/01/2026")["status"], "encerrado")
        self.assertEqual(self.cartao("28/11/2026 a 16/01/2027")["status"], "aberto")
        so_inicio = self.cartao("28/11/2025 a")
        self.assertEqual((so_inicio["prazo"], so_inicio["status"]), (None, "a confirmar"))
        self.assertEqual(self.cartao("Permanente")["status"], "a confirmar")
        self.assertEqual(self.cartao("Fluxo Contínuo", "encerradas")["status"], "encerrado")

    def test_insiste_quando_o_portal_trava(self):
        ok = types.SimpleNamespace(content=b"ok", raise_for_status=lambda: None)
        respostas = [requests.Timeout(), requests.Timeout(), ok]
        pausas = []

        def get(url, **_):
            r = respostas.pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        self.assertEqual(senai.criar_baixador(get, dormir=pausas.append)("u"), b"ok")
        respostas = [requests.Timeout()] * 99
        with self.assertRaises(RuntimeError):
            senai.criar_baixador(get, dormir=pausas.append)("u")
        self.assertEqual(len(respostas), 99 - len(senai.PAUSAS))
        horas = iter([0, senai.LIMITE + 1])
        with self.assertRaisesRegex(RuntimeError, "lento"):
            senai.criar_baixador(get, dormir=pausas.append, relogio=lambda: next(horas))("u")

    def test_link_de_prorrogacao_avisa(self):
        r = self.cartao("01/09/2026 a 01/10/2026", link="https://x.br/edital_de_prorrogacao.pdf")
        self.assertIn("prorrogação", r["conferir"])

    def chamada(self, hoje, regulamento="Submissão a té 22/01/27", resultado="resultado_2.pdf"):
        senai.REVISAR.clear()
        [c] = [c for c in json.loads(senai.LISTA.read_text(encoding="utf-8"))["chamadas"]
               if c["id"] == "smart-factory-finep-2026"]
        c = {**c, "provas": ["Submissão até 22/01/27"], "resultado": "resultado_2.pdf"}
        pagina = senai.ler_pagina("x", f"""<h1>Smart</h1><div class="categoria-card"></div>
            <a href="/media/filer_public/{resultado}">Baixar</a>""")
        r = senai.da_chamada(c, pagina, regulamento, hoje)
        atualizar_status(r, datetime.fromisoformat(f"{hoje}T12:00-03:00"))
        return r

    def test_rodada_seguinte_e_condicional(self):
        self.assertEqual(self.chamada("2026-12-23")["status"], "aberto")
        self.assertEqual(self.chamada("2027-01-25")["status"], "a confirmar")
        self.assertEqual(self.chamada("2027-03-01")["status"], "encerrado")

    def test_mudanca_no_site_pede_revisao(self):
        self.chamada("2026-12-23")
        self.assertEqual(senai.REVISAR, [])
        self.chamada("2026-12-23", regulamento="Submissão até 29/01/27")
        self.assertEqual(len(senai.REVISAR), 1)
        self.chamada("2026-12-23", resultado="resultado_3.pdf")
        self.assertEqual(len(senai.REVISAR), 1)

    def test_regulamento_ou_categoria_nova(self):
        senai.REVISAR.clear()
        pagina = senai.ler_pagina("x", """<h1>X</h1><div class="categoria-card"></div>
            <a href="/r_2027.pdf">Acesse o Regulamento Geral 2027</a>""")
        senai.conferir_regulamento("x", pagina, {"x": "r_2027.pdf"})
        self.assertEqual(senai.REVISAR, [])
        senai.conferir_regulamento("x", pagina, {"x": "r_2026.pdf"})
        senai.conferir_regulamento("nova", pagina, {})
        self.assertEqual(len(senai.REVISAR), 2)


class Credito(unittest.TestCase):
    LINHA = {"id": "x", "titulo_pagina": "Fundo Clima", "provas": ["R$ 20 milhões"],
             "alerta": "Até o fim do ano", "alerta_ate": "2026-12-31"}

    def avaliar(self, titulo="Fundo Clima", texto="Mínimo de R$ 20 milhões.",
                anterior=None, hoje="2026-12-23"):
        return credito.avaliar(self.LINHA, titulo, texto, anterior or {}, hoje)

    def test_prova_presente_e_ausente(self):
        self.assertIsNone(self.avaliar()["conferir"])
        self.assertIn("R$ 20", self.avaliar(texto="Mínimo de R$ 30 milhões.")["conferir"])

    def test_pagina_inicial_no_lugar_da_linha(self):
        r = self.avaliar(titulo="BNDES - O banco nacional do desenvolvimento")
        self.assertIn("não foi encontrada", r["conferir"])

    def test_alerta_vencido_e_pagina_mudada(self):
        antes = self.avaliar()
        depois = self.avaliar(texto="Novo. R$ 20 milhões.", anterior=antes, hoje="2027-01-04")
        self.assertIsNone(depois["alerta"])
        self.assertTrue(depois["conferir"])
        self.assertEqual((antes["mudou_em"], depois["mudou_em"]), (None, "2027-01-04"))

    def test_site_fora_do_ar_mantem_o_dado_anterior(self):
        def fora(sessao, url):
            raise OSError("fora do ar")
        with tempfile.TemporaryDirectory() as pasta:
            pasta = Path(pasta)
            guardado = {c: None for c in credito.COLUNAS}
            guardado.update(id="bndes-mi-bens", verificado_em="2026-12-01")
            armazenamento.gravar("credito.json", [guardado], pasta)
            falhas, _ = credito.executar(pasta, fora, pausa=0)
            self.assertIn("bndes-mi-bens", falhas)
            self.assertEqual(armazenamento.ler("credito.json", [], pasta), [guardado])

    def test_lista_bem_formada(self):
        linhas = json.loads(credito.LISTA.read_text(encoding="utf-8"))
        self.assertEqual(len({l["id"] for l in linhas}), len(linhas))
        for l in linhas:
            self.assertGreaterEqual(len(l["provas"]), 2, l["id"])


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

    def test_revisao_salva_os_dados_e_avisa(self):
        fonte = types.SimpleNamespace(capturar=lambda: [reg()], REVISAR=["Regulamento novo"])
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(executar(["x"], Path(d), lambda n: fonte), ["x (revisar)"])
            self.assertEqual(len(armazenamento.ler("editais.json", [], Path(d))), 1)


if __name__ == "__main__":
    unittest.main()
