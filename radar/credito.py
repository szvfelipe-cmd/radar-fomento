"""Vigia as linhas de crédito. Uso: python -m radar.credito

A lista fica em radar/linhas_credito.json e é mantida por pessoas. Cada linha
traz "provas": frases copiadas da página oficial. A cada rodada, o Radar abre a
página e confere se as frases continuam lá. Se uma sumir, a linha vai para
"conferir" e o programa termina com falha, para o GitHub mandar o e-mail. Taxas de juros não são guardadas: mudam e dependem do caso.
"""
import csv
import json
import os
import sys
import time
from pathlib import Path

from bs4 import BeautifulSoup

from . import armazenamento
from .util import agora, gerar_hash, limpar_espacos, normalizar, sessao_http

LISTA = Path(__file__).with_name("linhas_credito.json")
COLUNAS = (
    "orgao programa nome para_que quem_pode valor como_pedir temas foco_industria "
    "vantagem_nordeste alerta conferir link_publico verificado_em mudou_em id"
).split()


def baixar(sessao, url):
    resposta = sessao.get(url, timeout=40)
    resposta.raise_for_status()
    pagina = BeautifulSoup(resposta.content, "html.parser")
    titulo = limpar_espacos(pagina.title.get_text()) if pagina.title else ""
    for lixo in pagina.select("script, style, header, footer"):
        lixo.decompose()
    return titulo, limpar_espacos(pagina.get_text(" "))


def avaliar(linha, titulo, texto, anterior, hoje):
    """Monta o registro publicado a partir da lista e da página de hoje."""
    motivos = []
    # O BNDES devolve a página inicial, sem erro, quando a página não existe.
    no_ar = normalizar(titulo).startswith(normalizar(linha["titulo_pagina"]))
    if no_ar:
        pagina = normalizar(texto)
        for prova in linha["provas"]:
            if normalizar(prova) not in pagina:
                motivos.append(f"A página não diz mais: \"{prova}\".")
    else:
        motivos.append("A página da linha não foi encontrada no site.")
    alerta = linha["alerta"]
    if alerta and linha["alerta_ate"] and hoje > linha["alerta_ate"]:
        motivos.append(f"Passou a data do alerta: {alerta}.")
        alerta = None

    marca = gerar_hash(normalizar(texto)) if no_ar else anterior.get("hash_pagina")
    mudou = anterior.get("mudou_em")
    if anterior.get("hash_pagina") and marca != anterior["hash_pagina"]:
        mudou = hoje
    return {
        **{c: v for c, v in linha.items() if c not in ("titulo_pagina", "alerta_ate")},
        "alerta": alerta,
        "conferir": " ".join(motivos) or None,
        "verificado_em": hoje,
        "mudou_em": mudou,
        "hash_pagina": marca,
    }


def executar(pasta=armazenamento.PASTA, baixar=baixar, pausa=1.5):
    linhas = json.loads(LISTA.read_text(encoding="utf-8"))
    anteriores = {r["id"]: r for r in armazenamento.ler("credito.json", [], pasta)}
    hoje = agora().date().isoformat()
    sessao, paginas, saida, falhas = sessao_http(), {}, [], []
    for linha in linhas:
        url = linha["link_publico"]
        if url not in paginas:
            try:
                paginas[url] = baixar(sessao, url)
            except Exception as erro:
                print(f"{linha['id']}: {type(erro).__name__}: {erro}"[:200])
                paginas[url] = None
            time.sleep(pausa)  # o site do BNDES trava com acessos seguidos
        anterior = anteriores.get(linha["id"], {})
        if paginas[url]:
            saida.append(avaliar(linha, *paginas[url], anterior, hoje))
        else:
            falhas.append(linha["id"])
            if anterior:  # mantém o último dado bom, com a data em que foi visto
                saida.append(anterior)
    armazenamento.gravar("credito.json", saida, pasta)
    gravar_csv(saida, pasta)
    conferir = [r for r in saida if r["conferir"]]
    print(f"Crédito: {len(saida)} linhas, {len(conferir)} para conferir, {len(falhas)} sem acesso")
    for r in conferir:
        print(f"  {r['id']}: {r['conferir']}")
    return falhas, [r["id"] for r in conferir]


def gravar_csv(registros, pasta):
    temporario = pasta / "credito.csv.tmp"
    with temporario.open("w", encoding="utf-8-sig", newline="") as f:
        saida = csv.writer(f, delimiter=";")
        saida.writerow(COLUNAS)
        for r in registros:
            saida.writerow([armazenamento._celula(r[c]) for c in COLUNAS])
    os.replace(temporario, pasta / "credito.csv")


if __name__ == "__main__":
    falhas, conferir = executar()
    if falhas or conferir:
        sys.exit(f"FALHA no crédito. Sem acesso: {falhas}. Para conferir: {conferir}")
