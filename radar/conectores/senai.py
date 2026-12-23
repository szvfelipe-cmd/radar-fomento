"""Conector do SENAI: Plataforma Inovação para a Indústria.

Cuidados descobertos na investigação (dez/2026):
- O portal trava com acessos simultâneos. Uma página por vez, com pausa.
- Parte das chamadas está em cartões nas páginas de categoria. A aba "Chamadas
  abertas" tem chamadas vencidas: quem decide é o prazo.
- As outras só têm cronograma no Regulamento Geral (PDF). Elas ficam na lista
  radar/senai_regulamento.json, mantida por pessoas, com frases de prova.
- Quando sai regulamento ou resultado novo, a lista precisa de revisão. Os
  motivos vão para REVISAR, e a captura avisa por e-mail.
"""
import io
import json
import re
import time
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader

from ..modelo import novo_registro
from ..util import agora, gerar_hash, limpar_espacos, normalizar
from .embrapii import ultima_data

ORGAO = "SENAI"
BASE = "https://www.portaldaindustria.com.br/canais/plataforma-inovacao-para-industria/"
LISTA = Path(__file__).parent.parent / "senai_regulamento.json"
# Oferta permanente de parceria, uma por unidade do SENAI. Não é edital.
FORA = {"habitats-de-inovacao"}
REVISAR = []
# O portal cai em ondas de alguns minutos (trava ou devolve erro 502). Insistir
# depressa não resolve e sobrecarrega o site: as pausas aumentam a cada falha.
PAUSAS = (1.5, 5, 15, 45, 90, 120)  # segundos antes de cada tentativa
LIMITE = 14 * 60  # segundos
CABECALHO = {"User-Agent": "RadarDeFomento/1.0"}


def capturar():
    REVISAR.clear()
    baixar = criar_baixador()

    lista = json.loads(LISTA.read_text(encoding="utf-8"))
    inicio = baixar(BASE).decode("utf-8", "replace")
    no_site = set(re.findall(r"/categoria/([\w-]+)/", inicio))
    if not no_site:
        raise RuntimeError("SENAI: nenhuma categoria na página inicial")
    da_lista = {c["categoria"] for c in lista["chamadas"]}

    registros, paginas = {}, {}
    for categoria in sorted((no_site | da_lista) - FORA):
        paginas[categoria] = pagina = ler_pagina(categoria, baixar(endereco(categoria)))
        cartoes = ler_cartoes(categoria, pagina)
        for r in cartoes:  # a mesma chamada pode estar em duas categorias
            registros.setdefault(r["id_fonte"], r)
        if not cartoes:
            conferir_regulamento(categoria, pagina, lista["regulamentos"])

    pdfs = {}
    hoje = agora().date().isoformat()
    for chamada in lista["chamadas"]:
        pagina = paginas[chamada["categoria"]]
        url = link_do_regulamento(pagina)
        if url and url not in pdfs:
            leitor = PdfReader(io.BytesIO(baixar(url)))
            pdfs[url] = " ".join(p.extract_text() or "" for p in leitor.pages)
        r = da_chamada(chamada, pagina, pdfs.get(url, ""), hoje)
        registros[r["id_fonte"]] = r
    return list(registros.values())


def criar_baixador(get=None, dormir=time.sleep, relogio=time.monotonic):
    """Insiste nas páginas, com um limite de tempo para a captura inteira."""
    get = get or requests.Session().get
    inicio = relogio()

    def baixar(url):
        for pausa in PAUSAS:
            if relogio() - inicio > LIMITE:
                raise RuntimeError("SENAI: o portal está lento demais, captura interrompida")
            dormir(pausa)
            try:
                resposta = get(url, timeout=(10, 20), headers=CABECALHO)
                resposta.raise_for_status()
                return resposta.content
            except requests.RequestException as erro:
                ultimo = erro
        raise RuntimeError(f"SENAI: sem resposta após {len(PAUSAS)} tentativas: {url}") from ultimo

    return baixar


def endereco(categoria):
    return f"{BASE}categoria/{categoria}/"


def ler_pagina(categoria, conteudo):
    pagina = BeautifulSoup(conteudo, "html.parser")
    if not pagina.find("h1") or not pagina.select_one(".categoria-card"):
        raise RuntimeError(f"SENAI: página com formato desconhecido: {categoria}")
    return pagina


def ler_cartoes(categoria, pagina):
    registros = []
    for cartao in pagina.select(".card-chamada"):
        aba = cartao.find_parent(id=re.compile("^chamadas-"))
        titulo = cartao.select_one(".card-body strong")
        cabecalho = limpar_espacos(cartao.select_one(".card-header").get_text(" "))
        partes = re.match(r"Lançamento:(.*?)Inscrições:(.*)", cabecalho)
        if not aba or not titulo or not partes:
            raise RuntimeError(f"SENAI: cartão com formato desconhecido em {categoria}")
        titulo = limpar_espacos(titulo.get_text(" "))
        lancamento, inscricoes = ultima_data(partes[1]), partes[2].strip()
        # "28/11/2025 a" tem só o início: não é prazo.
        fim = re.search(r"\ba\s+(\d{1,2}/\d{1,2}/20\d\d)$", inscricoes)
        prazo = ultima_data(fim[1]) if fim else None
        edital = cartao.select_one(".card-footer a[href]")
        edital = edital["href"].strip() if edital else ""
        avisos = []
        if re.search("prorroga", edital, re.I):
            avisos.append("O link é de um edital de prorrogação: o prazo pode ser outro.")
        if not prazo and inscricoes.strip(" a"):
            avisos.append(f"Inscrições, segundo a página: {inscricoes}.")
        registros.append(novo_registro(
            texto=f"{cartao.get_text(' ')} Edital: {edital}",
            orgao=ORGAO,
            id_fonte=f"{lancamento}-{gerar_hash(normalizar(titulo))[:8]}",
            titulo=titulo,
            tipo_fonte=limpar_espacos(pagina.find("h1").get_text(" ")),
            modalidade="chamada com prazo" if prazo else None,
            data_publicacao=lancamento,
            prazo=prazo,
            prazo_origem=f"Página da categoria: inscrições de {inscricoes}" if prazo else None,
            situacao_fonte="aberta" if aba["id"].startswith("chamadas-aberta") else "encerrada",
            avisos=avisos,
            link_publico=endereco(categoria),
        ))
    return registros


def link_do_regulamento(pagina):
    for a in pagina.select("a[href]"):
        if "regulamento geral" in a.get_text(" ").lower():
            return urljoin(BASE, a["href"])
    return None


def ultimo_resultado(pagina):
    for a in pagina.select("a[href*=filer_public]"):
        if "resultado" in a["href"].lower():
            return a["href"].rsplit("/", 1)[-1]
    return None


def conferir_regulamento(categoria, pagina, conhecidos):
    """Categoria sem cartões: um regulamento novo pode ter aberto uma chamada."""
    atual = (link_do_regulamento(pagina) or "").rsplit("/", 1)[-1]
    if categoria not in conhecidos:
        REVISAR.append(f"Categoria nova no site: {categoria}")
    elif atual != conhecidos[categoria]:
        REVISAR.append(f"Regulamento novo em {categoria}: {atual or 'sem link'}")


def da_chamada(chamada, pagina, regulamento, hoje):
    """Monta o registro da lista, conferindo as provas na página e no PDF."""
    avisos = list(chamada.get("avisos", []))
    for lixo in pagina.select("script, style, header, footer"):
        lixo.decompose()
    texto = limpar_espacos(pagina.get_text(" "))
    # O PDF separa palavras no meio ("c ategoria"). Compara sem espaços.
    fonte = normalizar(f"{texto} {regulamento}").replace(" ", "")
    problemas = [
        f"O site não diz mais: \"{prova}\"."
        for prova in chamada["provas"]
        if normalizar(prova).replace(" ", "") not in fonte
    ]
    if "resultado" in chamada and ultimo_resultado(pagina) != chamada["resultado"]:
        problemas.append("Saiu um resultado novo: conferir se ainda há recursos.")
    REVISAR.extend(f"{chamada['titulo']}: {p}" for p in problemas)

    prazo, hora, origem = chamada["prazo"], chamada["prazo_hora"], chamada["prazo_origem"]
    depois = chamada.get("depois")  # rodada seguinte, que pode ou não acontecer
    if depois and prazo < hoje <= depois["ate"]:
        prazo = hora = origem = None
        avisos.append(depois["aviso"])
    return novo_registro(
        texto=texto,
        orgao=ORGAO,
        id_fonte=chamada["id"],
        titulo=chamada["titulo"],
        tipo_fonte=limpar_espacos(pagina.find("h1").get_text(" ")),
        modalidade="chamada com prazo" if prazo else None,
        publico=chamada.get("publico"),
        valor=chamada.get("valor"),
        data_publicacao=chamada["data_publicacao"],
        prazo=prazo,
        prazo_hora=hora,
        prazo_origem=origem,
        situacao_fonte=chamada["situacao_fonte"],
        avisos=avisos + problemas,
        link_publico=endereco(chamada["categoria"]),
    )
