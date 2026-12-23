"""Conector da EMBRAPII: lê a página HTML de cada chamada.

Cuidados descobertos na investigação (dez/2026):
- A lista completa está no mapa do site. A página de transparência mostra
  menos chamadas; as duas são somadas para não perder nada.
- O prazo vem da tabela "Cronograma": a primeira linha de submissão ou envio.
  Em seleções de duas etapas, quem perde a primeira fica de fora.
- As chamadas antigas foram republicadas em outubro de 2024, na troca do site.
  Essa data não é a de publicação do edital.
"""
import re
import time
from datetime import date

from bs4 import BeautifulSoup

from ..modelo import novo_registro
from ..util import limpar_espacos, normalizar_url, sessao_http

ORGAO = "EMBRAPII"
BASE = "https://embrapii.org.br/chamadas-publicas/"
MAPA = "https://embrapii.org.br/chamadas_publicas-sitemap.xml"
TRANSPARENCIA = "https://embrapii.org.br/transparencia/"
MESES = (
    "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro"
).split()


def capturar():
    sessao = sessao_http()

    def baixar(url):
        resposta = sessao.get(url, timeout=60)
        resposta.raise_for_status()
        return resposta.content

    do_mapa = re.findall(r"<loc>\s*([^<\s]+)", baixar(MAPA).decode("utf-8"))
    pagina = BeautifulSoup(baixar(TRANSPARENCIA), "html.parser")
    da_transparencia = [a.get("href", "") for a in pagina.select("a.title-single-item-listagem")]
    for nome, links in (("mapa do site", do_mapa), ("transparência", da_transparencia)):
        if not any(_e_chamada(link) for link in links):
            raise RuntimeError(f"EMBRAPII: nenhuma chamada na lista ({nome})")

    urls = {normalizar_url(u) for u in do_mapa + da_transparencia if _e_chamada(u)}
    registros = []
    for url in sorted(urls):
        registros.append(converter(url, baixar(url)))
        time.sleep(0.3)  # gentileza com o site
    return registros


def _e_chamada(url):
    return url.startswith(BASE) and url.rstrip("/") != BASE.rstrip("/")


def converter(url, conteudo):
    pagina = BeautifulSoup(conteudo, "html.parser")
    titulo = pagina.find("h1")
    corpo = pagina.select_one("div.chamadas-publicas-content")
    if not titulo or not corpo:
        raise RuntimeError(f"EMBRAPII: página com formato desconhecido: {url}")
    for lixo in corpo.select("script, style, s, del, strike"):  # riscado = data antiga
        lixo.decompose()
    titulo = limpar_espacos(titulo.get_text(" "))
    texto = limpar_espacos(corpo.get_text(" "))

    prazo, origem, publicacao, avisos = ler_cronograma(corpo)
    if not publicacao:
        achado = re.search(rb'"datePublished":"(\d{4}-\d\d-\d\d)', conteudo)
        publicacao = achado[1].decode() if achado else None
        if publicacao and publicacao.startswith("2024-10"):
            publicacao = None
    if prazo and publicacao and prazo < publicacao:
        avisos.append("O prazo lido é anterior à publicação.")

    encerrada = re.search(r"resultado (final|preliminar)", titulo, re.I) or re.search(
        r"chamada encerrada|torna público o resultado final", texto, re.I
    )
    codigo = re.search(r"(?<!\d)\d{1,3}/20\d{2}(?!\d)", titulo)
    # Credenciamento é sempre para ICTs. Nos demais tipos, a IA lê o texto.
    credenciamento = re.search(r"chamada pública.*(centro de competência|unidades)", titulo, re.I)
    return novo_registro(
        texto=texto,
        orgao=ORGAO,
        id_fonte=url.rstrip("/").rsplit("/", 1)[-1],
        codigo_edital=codigo[0] if codigo else None,
        titulo=titulo,
        modalidade="chamada com prazo" if prazo else None,
        publico=["ICT"] if credenciamento else None,
        data_publicacao=publicacao,
        prazo=prazo,
        prazo_origem=origem,
        avisos=avisos,
        situacao_fonte="encerrada" if encerrada else None,
        link_publico=url,
    )


def ler_cronograma(corpo):
    """Devolve prazo, trecho de onde ele saiu, data de publicação e avisos."""
    prazo = origem = publicacao = None
    avisos = []
    for linha in corpo.select("tr"):
        celulas = [limpar_espacos(c.get_text(" ")) for c in linha.find_all(["td", "th"])]
        if len(celulas) < 2:
            continue
        etapa = celulas[0]
        if not publicacao and re.match(r"(publicação|abertura)", etapa, re.I):
            publicacao = ultima_data(celulas[-1])
        if not origem and re.match(r"(submiss|envio|inscriç)", etapa, re.I):
            origem = f"Cronograma: {' | '.join(celulas)}"
            if len(celulas) == 2:
                prazo = ultima_data(celulas[1])
            if not prazo:
                avisos.append(f"Não foi possível ler o prazo em: {origem}.")
    return prazo, origem, publicacao, avisos


def ultima_data(texto):
    """Última data completa do texto. Em intervalos, é a data final."""
    datas = []
    for m in re.finditer(r"(\d{1,2})/(\d{1,2})/(20\d\d)", texto):
        datas.append((m.start(), m[3], m[2], m[1]))
    for m in re.finditer(r"(\d{1,2})º? de (\w+)(?: de)? (20\d\d)", texto, re.I):
        if m[2].lower() in MESES:
            datas.append((m.start(), m[3], MESES.index(m[2].lower()) + 1, m[1]))
    if not datas:
        return None
    _, ano, mes, dia = max(datas)
    try:
        return date(int(ano), int(mes), int(dia)).isoformat()
    except ValueError:
        return None
