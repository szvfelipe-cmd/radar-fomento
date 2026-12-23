"""Suas escolhas sobre os editais, em dados/curadoria.csv.

A captura lê este arquivo e nunca escreve nele. Uso:

  python -m radar.curadoria     acrescenta os editais abertos que faltam

Linhas que já existem não são alteradas. Célula vazia = sem opinião.
"""
import csv
import io

from . import armazenamento

ARQUIVO = "curadoria.csv"
COLUNAS = ["id", "titulo", "destaque", "foco_industria", "regiao_nordeste", "resumo", "comentario"]
SIM_NAO = {"sim": True, "s": True, "não": False, "nao": False, "n": False}


def identificar(r):
    return f"{r['orgao']}|{r['id_fonte'] or r['chave']}"


def _texto(arquivo):
    dados = arquivo.read_bytes()
    try:
        return dados.decode("utf-8-sig")
    except UnicodeDecodeError:  # o Excel pode salvar no formato antigo do Windows
        return dados.decode("cp1252")


def _separador(texto):
    return ";" if ";" in texto.split("\n", 1)[0] else ","


def ler(pasta=armazenamento.PASTA):
    """Devolve ({id: escolhas}, [problemas])."""
    arquivo = pasta / ARQUIVO
    if not arquivo.exists():
        return {}, []
    texto = _texto(arquivo)
    linhas = csv.DictReader(io.StringIO(texto, newline=""), delimiter=_separador(texto))
    faltam = [c for c in COLUNAS if c not in (linhas.fieldnames or [])]
    if faltam:
        return {}, [f"faltam colunas: {', '.join(faltam)}"]
    escolhas, problemas = {}, []
    for linha in linhas:
        limpa = {c: (linha[c] or "").strip() or None for c in COLUNAS}
        if not limpa["id"]:
            if any(limpa.values()):
                problemas.append(f"linha sem id: {limpa['titulo']}")
            continue
        for campo in ("destaque", "foco_industria", "regiao_nordeste"):
            valor = limpa[campo]
            if valor is None:
                continue
            limpa[campo] = SIM_NAO.get(valor.lower())
            if limpa[campo] is None:
                problemas.append(f"{limpa['id']}: em {campo}, use sim ou não (está \"{valor}\")")
        if limpa["id"] in escolhas:
            problemas.append(f"{limpa['id']}: aparece duas vezes")
        escolhas[limpa["id"]] = limpa
    return escolhas, problemas


def aplicar(registros, escolhas):
    """A sua escolha vale mais que a fonte e a IA. Devolve ids que não existem."""
    por_id = {identificar(r): r for r in registros}
    for chave, escolha in escolhas.items():
        r = por_id.get(chave)
        if not r:
            continue
        for campo in ("foco_industria", "regiao_nordeste", "resumo"):
            if escolha[campo] is not None:
                r[campo] = escolha[campo]
        if escolha["resumo"]:
            r["revisado"] = True
    return [c for c in escolhas if c not in por_id]


def completar(registros, pasta=armazenamento.PASTA):
    """Acrescenta no fim do arquivo os abertos que ainda não estão nele."""
    escolhas, problemas = ler(pasta)
    if problemas:
        raise SystemExit("Corrija antes a curadoria: " + "; ".join(problemas))
    novos = [r for r in registros if r["status"] != "encerrado" and not r["conferido"]
             and identificar(r) not in escolhas]
    if not novos:
        return 0
    arquivo = pasta / ARQUIVO
    texto = _texto(arquivo) if arquivo.exists() else ";".join(COLUNAS)
    texto = texto.rstrip("\r\n")
    separador = _separador(texto)
    colunas = next(csv.reader([texto.split("\n", 1)[0].strip()], delimiter=separador))
    saida = io.StringIO()
    escritor = csv.DictWriter(saida, colunas, restval="", delimiter=separador, lineterminator="\r\n")
    escritor.writerows({"id": identificar(r), "titulo": r["titulo"]} for r in novos)
    # O que já estava escrito é copiado sem mudança.
    arquivo.write_bytes((texto + "\r\n" + saida.getvalue()).encode("utf-8-sig"))
    return len(novos)


if __name__ == "__main__":
    print(f"{completar(armazenamento.ler('editais.json', []))} editais acrescentados em dados/{ARQUIVO}")
