"""Conector do Banco do Nordeste: editais do Fundeci e do Fundo Sustentabilidade.

Cuidados descobertos na investigação (dez/2026):
- A lista traz todos os editais numa página só, com a etiqueta "Inscrições
  Abertas", "Inscrições Encerradas" ou "Concluído".
- A página de cada edital só tem arquivos. O prazo está no quadro de prazos do
  PDF, e comunicados podem prorrogar.
- O endereço só mostra os arquivos quando leva o número do edital (assetEntryId).
"""
import re
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup

from ..confianca import DATA, _iso, ler_datas, ler_pdf
from ..modelo import novo_registro
from ..util import agora, limpar_espacos, sessao_http

ORGAO = "BNB"
REVISAR = []
LISTA = "https://www.bnb.gov.br/fundeci/editais"
SITUACOES = {"inscrições abertas": "aberta", "inscrições encerradas": "encerrada", "concluído": "encerrada"}
TAMANHO_TEXTO = 40000  # letras do edital guardadas para a IA


def capturar():
    REVISAR.clear()
    sessao = sessao_http()

    def baixar(url):
        resposta = sessao.get(url, timeout=60)
        resposta.raise_for_status()
        return resposta.content

    itens = ler_lista(baixar(LISTA))
    ano = agora().year
    registros = []
    for item in itens:
        if item["situacao"] == "encerrada" and item["ano"] and item["ano"] < ano - 1:
            continue
        arquivos = ler_arquivos(baixar(item["link"]), item["link"])
        if not arquivos:
            REVISAR.append(f"Edital do BNB sem arquivos: {item['titulo']}")
        textos = []
        if item["situacao"] != "encerrada":
            textos = [(nome, ler_pdf(baixar(url))) for nome, url in arquivos
                      if not re.search(r"resultado", nome, re.I)]
        registros.append(converter(item, textos, [nome for nome, _ in arquivos]))
    return registros


def ler_lista(conteudo):
    pagina = BeautifulSoup(conteudo, "html.parser")
    itens = []
    for linha in pagina.select("li.list-group-item"):
        link = linha.select_one('a[href*="/content/"]')
        if not link:
            continue
        partes = urlsplit(link["href"])
        # Do endereço enorme do site, só o número do edital é necessário.
        chave, numero = next(((k, v[0]) for k, v in parse_qs(partes.query).items()
                              if k.endswith("INSTANCE_" + partes.path.split("/asset_publisher/")[1].split("/")[0]
                                            + "_assetEntryId") and k.startswith("_com")), (None, None))
        if not numero:
            raise RuntimeError("BNB: endereço de edital com formato desconhecido")
        titulo = limpar_espacos(link.get_text(" "))
        rotulos = [limpar_espacos(r.get_text(" ")).lower() for r in linha.select(".label-item")]
        situacao = next((SITUACOES[r] for r in rotulos if r in SITUACOES), None)
        ano = re.search(r"\d{1,3}/(20\d\d)", titulo)
        itens.append({
            "titulo": titulo,
            "situacao": situacao,
            "ano": int(ano[1]) if ano else None,
            "id": numero,
            "link": f"https://{partes.netloc}{partes.path}?{chave}={numero}",
        })
    if not itens:
        raise RuntimeError("BNB: a lista de editais veio vazia")
    return itens


def ler_arquivos(conteudo, base):
    pagina = BeautifulSoup(conteudo, "html.parser")
    return [(limpar_espacos(a.get_text(" ")), urljoin(base, a["href"]))
            for a in pagina.select('a[href*="/documents/"]') if ".pdf" in a["href"].lower()]


def converter(item, textos, nomes):
    """O prazo é a maior data de envio entre o edital, as erratas e os comunicados."""
    envios = [(data, nome, trecho) for nome, texto in textos
              for tipo, data, _, trecho in ler_datas(texto) if tipo == "envio"]
    prazo, nome, trecho = max(envios, default=(None, None, None))
    publicacao = None
    for _, texto in textos:
        achado = re.search(r"Publicação do Edital\s*" + DATA.pattern, texto, re.I)
        if achado:
            publicacao = _iso(DATA.search(achado[0]))
            break
    codigo = re.search(r"\d{1,3}/20\d\d", item["titulo"])
    return novo_registro(
        texto=" ".join(t for _, t in textos)[:TAMANHO_TEXTO] or "Arquivos: " + "; ".join(nomes),
        orgao=ORGAO,
        id_fonte=item["id"],
        codigo_edital=codigo[0] if codigo else None,
        titulo=item["titulo"],
        modalidade="chamada com prazo" if prazo else None,
        data_publicacao=publicacao,
        prazo=prazo,
        prazo_origem=f"PDF {nome}: {trecho}" if prazo else None,
        situacao_fonte=item["situacao"],
        regiao_nordeste=True,  # área de atuação do banco: Nordeste, norte de MG e do ES
        link_publico=item["link"],
    )
