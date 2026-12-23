"""Conector do CNPq: lê a página HTML de cada chamada no gov.br.

Cuidados descobertos na investigação (dez/2026):
- A lista de resultados é instável: a ordem muda entre uma página e outra, itens
  se repetem e outros somem. Por isso somamos três caminhos: as listas do site,
  a busca pelo número da chamada e as chamadas que o Radar já conhece.
- O prazo vem da página da chamada. Notícias e PDFs guardam o prazo antigo.
- Muitas chamadas foram republicadas na troca do site. "Publicado em" muito
  depois do início das inscrições não é a data de publicação do edital.
"""
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from bs4 import BeautifulSoup

from .. import armazenamento
from ..modelo import novo_registro
from ..util import agora, limpar_espacos, sessao_http

ORGAO = "CNPq"
REVISAR = []
BASE = "https://www.gov.br/cnpq/pt-br/chamadas/"
PASTAS = BASE + "todas-as-chamadas/"
ABERTAS, ANALISE, RESULTADOS = "abertas-para-submissao", "analise-em-andamento", "resultados-publicados"
SITUACAO = {ABERTAS: "aberta", ANALISE: "encerrada", RESULTADOS: "encerrada"}
FOLGA = 6  # números testados depois do maior conhecido
DATA = r"(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4}|\d{2})(?!\d)"
PERIODO = re.compile(rf"inscriç[^:\d]{{0,30}}(?:\d[^:\d]{{0,20}})?:\s*{DATA}\s*(?:a|à|até)\s*{DATA}", re.I)


def capturar():
    REVISAR.clear()
    sessao = sessao_http()

    def baixar(url, opcional=False):
        time.sleep(0.3)  # gentileza com o site
        resposta = sessao.get(url, timeout=40)
        if opcional and resposta.status_code in (401, 403, 404):
            return None
        resposta.raise_for_status()
        return BeautifulSoup(resposta.content, "html.parser")

    hoje = agora().date()
    guardadas = {
        r["link_publico"]
        for r in armazenamento.ler("editais.json", [])
        if r["orgao"] == ORGAO
    }
    with ThreadPoolExecutor(3) as fila:
        listadas = ler_listas(baixar, fila)
        achadas = procurar_numeros(baixar, fila, listadas, hoje.year)
        urls = {u for u, item in listadas.items() if recente(u, item, hoje)}
        urls |= achadas | guardadas
        # Só as já guardadas podem ter saído do ar: aí ganham "sumiu_em".
        paginas = fila.map(
            lambda u: (u, baixar(u, opcional=u in guardadas and u not in listadas)), sorted(urls)
        )
        return [
            converter(url, pagina, listadas.get(url, {}).get("situacao"))
            for url, pagina in paginas
            if pagina is not None and not restrita(pagina)
        ]


def ler_listas(baixar, fila):
    """Devolve {endereço: título, situação e texto} das três listas, inteiras."""
    listadas = {}
    for nome in (RESULTADOS, ANALISE, ABERTAS):  # se repetir, vale a última
        primeira = baixar(BASE + nome)
        inicios = [
            int(m[1])
            for a in primeira.select("a[href*=b_start]")
            if (m := re.search(r"b_start:int=(\d+)", a["href"]))
        ]
        outras = [f"{BASE}{nome}?b_start:int={i}" for i in range(20, max(inicios, default=0) + 1, 20)]
        for pagina in [primeira, *fila.map(baixar, outras)]:
            itens = pagina.select("#content-core .item")
            if not itens:
                raise RuntimeError(f"CNPq: lista vazia ou com formato novo: {nome}")
            for item in itens:
                link = item.select_one("h2.headline a[href]")
                if not link:
                    raise RuntimeError(f"CNPq: item sem link na lista: {nome}")
                url = link["href"].split("?")[0]
                if "chamadas-para-testes" in url:  # rascunho deixado no site
                    continue
                listadas[url] = {
                    "titulo": limpar_espacos(link.get_text(" ")),
                    "situacao": SITUACAO[nome],
                    "texto": limpar_espacos(item.get_text(" ")),
                }
    return listadas


def recente(url, item, hoje):
    """Chamadas do ano atual e do anterior, ou que receberam propostas há menos de 2 anos."""
    if item["situacao"] == "aberta":
        return True
    ano = re.search(r"/todas-as-chamadas/(?:chamadas-)?(\d{4})/", url)
    if ano and int(ano[1]) >= hoje.year - 1:
        return True
    prazos = [p[1] for p in ler_periodos(item["texto"])]
    return bool(prazos) and (hoje - date.fromisoformat(max(prazos))).days <= 730


def procurar_numeros(baixar, fila, listadas, ano_atual):
    """Testa os números que não estão nas listas. Devolve as páginas encontradas."""
    pastas = []
    for ano in (ano_atual - 1, ano_atual):
        conhecidos = {
            int(m[1])
            for url in listadas
            if (m := re.search(rf"/chamada\w*-(?:no|ndeg)-0*(\d+)-{ano}(?:-\d)?/", url))
        }
        for n in range(1, max(conhecidos, default=0) + FOLGA):
            if n not in conhecidos:
                nomes = dict.fromkeys((f"{n:02d}", str(n)))
                pastas += [
                    f"{PASTAS}chamadas-{ano}/chamada-{tipo}-{x}-{ano}"
                    for x in nomes for tipo in ("no", "ndeg")
                ]
    achadas = set()
    for pasta, pagina in zip(pastas, fila.map(lambda u: baixar(u, opcional=True), pastas)):
        if pagina is None or restrita(pagina):
            continue
        filhas = paginas_da_pasta(pasta, pagina)
        if not filhas:
            REVISAR.append(f"Chamada sem página própria, só com arquivos: {pasta}")
        achadas |= filhas
    return achadas


def paginas_da_pasta(pasta, pagina):
    links = {a["href"].split("?")[0] for a in pagina.select("#content-core a[href]")}
    return {
        u for u in links
        if u.startswith(pasta + "/") and not u.endswith("/view") and not re.search(r"\.\w{3,4}$", u)
    }


def restrita(pagina):
    """Número inexistente (ou ainda não publicado) abre com "Conteúdo Restrito"."""
    titulo = pagina.find("h1") or pagina.find("title")
    return bool(titulo) and "Conteúdo Restrito" in titulo.get_text()


def converter(url, pagina, situacao=None):
    corpo = pagina.select_one("#content")
    titulo = corpo and corpo.find("h1")
    if not titulo:
        raise RuntimeError(f"CNPq: página com formato desconhecido: {url}")
    titulo = limpar_espacos(titulo.get_text(" "))
    for lixo in corpo.select("script, style, s, del, strike, .social-links"):  # riscado = antigo
        lixo.decompose()
    texto = limpar_espacos(corpo.get_text(" "))
    marcas = set(re.findall(r"#(abertas|resultados)\b", texto))
    if not situacao and len(marcas) == 1:
        situacao = "aberta" if marcas == {"abertas"} else "encerrada"

    avisos = []
    periodos = ler_periodos(texto)
    inicio = min((p[0] for p in periodos), default=None)
    prazo, origem = max(((p[1], p[2]) for p in periodos), default=(None, None))
    if len(periodos) > 1:
        avisos.append("Há mais de um período de inscrição. O prazo guardado é o último.")
        situacao = None if situacao == "encerrada" else situacao  # pode haver rodada aberta
    if not periodos and re.search(r"inscriç[^.]{0,40}\d{1,2}\s*/\s*\d", texto, re.I):
        avisos.append("Há data de inscrição na página, mas não foi possível ler o prazo.")
    if prazo and prazo < inicio:
        avisos.append("O fim das inscrições é anterior ao início.")

    publicacao = re.search(rf"Publicado em {DATA}", texto)
    publicacao = para_iso(*publicacao.groups()) if publicacao else None
    # Sem o início das inscrições não dá para saber se a página foi republicada.
    if publicacao and (not inicio or dias(inicio, publicacao) > 7):
        publicacao = None
    codigo = re.search(r"(?<!\d)0*(\d{1,3})\s*/\s*(20\d{2})(?!\d)", titulo)
    return novo_registro(
        texto=texto,
        orgao=ORGAO,
        id_fonte=url.removeprefix(PASTAS),
        codigo_edital=f"{int(codigo[1]):02d}/{codigo[2]}" if codigo else None,
        titulo=titulo,
        modalidade="chamada com prazo" if prazo else None,
        data_publicacao=publicacao,
        prazo=prazo,
        prazo_origem=origem,
        situacao_fonte=situacao,
        avisos=avisos,
        link_publico=url,
    )


def ler_periodos(texto):
    """Todos os "Inscrições: início a fim", com o trecho de onde saíram."""
    periodos = []
    for m in PERIODO.finditer(texto):
        inicio, fim = para_iso(*m.groups()[:3]), para_iso(*m.groups()[3:])
        if inicio and fim:
            periodos.append((inicio, fim, limpar_espacos(m[0])))
    return periodos


def para_iso(dia, mes, ano):
    try:
        return date(int(ano) + (2000 if len(ano) == 2 else 0), int(mes), int(dia)).isoformat()
    except ValueError:
        return None


def dias(de, ate):
    return (date.fromisoformat(ate) - date.fromisoformat(de)).days
