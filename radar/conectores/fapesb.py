"""Conector da FAPESB: API do site para a lista, página e PDFs para o resto.

Cuidados descobertos na investigação (dez/2026):
- A lista paginada do site repete itens e esconde outros. Usar a API.
- "end_date" é o fim de todo o processo, NÃO o prazo de inscrição. Não usar.
- "Abertos" não garante inscrição aberta. Resultado publicado e prazo vencido
  valem mais.
- As erratas em PDF mudam o prazo. Vale o que vem depois de "Leia-se".
- "start_date" às vezes tem o ano errado.
"""
import io
import re
import time
from datetime import date
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from pypdf import PdfReader

from ..modelo import novo_registro
from ..util import agora, limpar_espacos, sessao_http
from .embrapii import ultima_data

ORGAO = "FAPESB"
SITE = "https://www.ba.gov.br/fapesb"
API = f"{SITE}/jsonapi/node/edital"
# Corte fixo: editais publicados antes disso só entram se ainda estiverem "Abertos".
INICIO = "2024-12-01"

ETAPA = re.compile(
    r"(preenchimento|submiss[ãa]o|envio|encaminhamento|inscriç(?:ão|ões)|"
    r"apresentação (?:d[ae]s? )?propostas?)",
    re.I,
)
# Etapas que também falam em "envio" mas não são o prazo para se candidatar.
OUTRA_ETAPA = re.compile(
    r"recurso|resultado|contrata|relat[óo]rio|parecer|a partir|in[íi]cio|abertura|"
    r"lançamento|divulga|julgamento|avalia|impugna|(?:2ª|segunda) (?:fase|etapa)|etapa (?:2|II)\b",
    re.I,
)
DATA = r"\d{1,2}(?:/\d{1,2}/|º? de \w+(?: de)? )20\d\d"


def capturar():
    sessao = sessao_http()
    itens = _listar(sessao)
    registros = []
    for item in itens:
        aberto = item["situacao"] == "Abertos"
        if not aberto and item["criado"] < INICIO:
            continue
        # O redirecionamento entrega o endereço público do edital.
        desvio = sessao.get(f"{SITE}/node/{item['id']}", timeout=60, allow_redirects=False)
        desvio.raise_for_status()
        link = urljoin(SITE, desvio.headers["Location"]).replace("http://", "https://", 1)
        resposta = sessao.get(link, timeout=60)
        resposta.raise_for_status()
        pagina = BeautifulSoup(resposta.content, "html.parser")
        prazo_pdf = _prazo_dos_pdfs(sessao, pagina) if aberto else (None, None, [])
        registros.append(converter(item, link, pagina, prazo_pdf, agora().date().isoformat()))
        time.sleep(0.2)
    return registros


def _listar(sessao):
    itens, inicio = {}, 0
    while True:
        resposta = sessao.get(
            API,
            params={"page[limit]": 50, "page[offset]": inicio, "sort": "-created",
                    "include": "edital_status,edital_category"},
            timeout=60,
        )
        resposta.raise_for_status()
        dados = resposta.json()
        nomes = {i["id"]: i["attributes"].get("name") for i in dados.get("included", [])}
        for x in dados["data"]:
            a = x["attributes"]
            itens[a["drupal_internal__nid"]] = {
                "id": str(a["drupal_internal__nid"]),
                "criado": a["created"][:10],
                "inicio": a["start_date"],
                "corpo": (a["body"] or {}).get("value") or "",
                "situacao": _nome(x, "edital_status", nomes),
                "categoria": _nome(x, "edital_category", nomes),
            }
        if "next" not in dados["links"]:
            break
        inicio += 50

    # Confere com os totais que o próprio site mostra ("Abertos 7 Fechados 532").
    resposta = sessao.get(f"{SITE}/editais", timeout=60)
    resposta.raise_for_status()
    texto = limpar_espacos(BeautifulSoup(resposta.content, "html.parser").get_text(" "))
    totais = re.search(r"Abertos (\d+) Fechados (\d+)", texto)
    if not totais:
        raise RuntimeError("FAPESB: não achei os totais na página de editais")
    for situacao, esperado in zip(("Abertos", "Fechados"), totais.groups()):
        achados = sum(i["situacao"] == situacao for i in itens.values())
        if achados < int(esperado):
            raise RuntimeError(f"FAPESB: {achados} editais {situacao}, o site mostra {esperado}")
    return list(itens.values())


def _nome(item, relacao, nomes):
    dado = item["relationships"][relacao]["data"]
    return nomes.get(dado["id"]) if dado else None


def converter(item, link, pagina, prazo_pdf, hoje):
    titulo = pagina.select_one("h1.field--name-title")
    if not titulo:
        raise RuntimeError(f"FAPESB: página sem título: {link}")
    titulo = limpar_espacos(titulo.get_text(" "))
    corpo = BeautifulSoup(item["corpo"], "html.parser")
    for lixo in corpo.select("script, style, s, del, strike"):
        lixo.decompose()
    texto = limpar_espacos(corpo.get_text(" "))

    da_pagina, trecho = achar_prazo(texto)
    do_pdf, trecho_pdf, avisos = prazo_pdf
    avisos = list(avisos)
    prazo, origem = decidir_prazo(
        (da_pagina, trecho and f"Página: {trecho}"), (do_pdf, trecho_pdf), hoje, avisos
    )

    situacao = {"Abertos": "aberta", "Fechados": "encerrada"}.get(item["situacao"])
    if situacao == "aberta" and _tem_resultado(pagina):
        if prazo and prazo >= hoje:
            avisos.append("Já há resultados publicados; pode ser de outra etapa ou linha.")
        elif not avisos:
            situacao = "encerrada"
            avisos.append("O site diz aberto, mas já publicou resultados.")

    codigo = re.search(r"(?<!\d)(?!20\d\d)(\d{1,4})\s*/\s*(20\d{2})(?!\d)", titulo)
    return novo_registro(
        texto=texto,
        orgao=ORGAO,
        id_fonte=item["id"],
        codigo_edital=f"{codigo[1]}/{codigo[2]}" if codigo else None,
        titulo=titulo,
        tipo_fonte=item["categoria"],
        modalidade="chamada com prazo" if prazo else None,
        abrangencia="BA",
        regiao_nordeste=True,
        data_publicacao=_publicacao(item),
        prazo=prazo,
        prazo_origem=origem,
        avisos=avisos,
        situacao_fonte=situacao,
        link_publico=link,
    )


def _publicacao(item):
    """Usa a data de início só quando ela é coerente com a criação da página."""
    criado, inicio = item["criado"], item["inicio"]
    if inicio and abs((date.fromisoformat(inicio) - date.fromisoformat(criado)).days) <= 31:
        return inicio
    return criado


def achar_prazo(texto):
    """Primeira etapa de candidatura com data. Devolve a data e o trecho."""
    for m in ETAPA.finditer(texto):
        resto = texto[m.start():m.start() + 220]
        # Aceita intervalo: "09/10 até 07/12/2023" ou "01/03/2027 a 05/04/2027".
        achado = re.match(rf".{{0,130}}?{DATA}(?:\s*(?:a|até)\s*(?:o dia )?{DATA})?", resto)
        if not achado:
            continue
        antes = texto[max(0, m.start() - 25):m.start()]
        if OUTRA_ETAPA.search(antes + achado[0]):
            continue
        data = ultima_data(achado[0])
        if data:
            return data, achado[0]
    return None, None


def decidir_prazo(pagina, pdf, hoje, avisos):
    """Compara o prazo da página com o do PDF mais recente."""
    if not pagina[0] or not pdf[0] or pagina[0] == pdf[0]:
        return pagina if pagina[0] else pdf
    avisos.append(f"A página diz {_br(pagina[0])} e o PDF diz {_br(pdf[0])}.")
    if (pagina[0] >= hoje) != (pdf[0] >= hoje):
        return None, None  # um diz aberto e o outro encerrado: uma pessoa decide
    return min(pagina, pdf, key=lambda p: p[0])


def _br(data):
    return "/".join(reversed(data.split("-")))


def _arquivos(pagina):
    """Links dos documentos, com a seção (Edital, Erratas, Resultados...)."""
    for a in pagina.select(".accordion a[href], .accordion-item a[href]"):
        nome = limpar_espacos(a.get_text(" "))
        secao = a.find_previous(class_="accordion-header")
        if secao and nome and nome != "Baixar":
            yield limpar_espacos(secao.get_text(" ")).rstrip(" :"), nome, a["href"]


def _tem_resultado(pagina):
    return any(secao.startswith("Resultado") for secao, _, _ in _arquivos(pagina))


def _prazo_dos_pdfs(sessao, pagina):
    """Prazo da errata mais recente que trata de prazo; se não houver, do edital."""
    documentos = {"Edital": [], "Erratas": []}
    for secao, nome, href in _arquivos(pagina):
        if secao in documentos and ".pdf" in href.lower():
            url = urljoin("https://www.ba.gov.br/", href).replace("http://", "https://", 1)
            if (nome, url) not in documentos[secao]:
                documentos[secao].append((nome, url))
    avisos = []
    for nome, url in documentos["Erratas"][::-1] + documentos["Edital"]:
        try:
            resposta = sessao.get(url, timeout=60)
            resposta.raise_for_status()
            texto = " ".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(resposta.content)).pages)
        except Exception as erro:  # PDF com defeito não pode derrubar a fonte
            avisos.append(f"Não consegui ler o PDF {nome} ({type(erro).__name__}).")
            continue
        texto = limpar_espacos(texto)
        if not texto:
            avisos.append(f"O PDF {nome} é uma imagem, sem texto para ler.")
            continue
        partes = re.split(r"leia[- ]se", texto, flags=re.I)
        data, trecho = achar_prazo(partes[-1])
        if data:
            return data, f"PDF {nome}: {trecho}", avisos
    return None, None, avisos
