"""Lê e grava os arquivos da pasta dados/."""
import csv
import json
import os
from pathlib import Path

from .modelo import CAMPOS

PASTA = Path(__file__).resolve().parent.parent / "dados"
FORA_DO_CSV = {"historico_prazo", "hash_texto", "avisos", "etapas_anteriores", "confianca_prova"}


def ler(nome, padrao, pasta=PASTA):
    arquivo = pasta / nome
    if not arquivo.exists():
        return padrao
    return json.loads(arquivo.read_text(encoding="utf-8"))


def gravar(nome, conteudo, pasta=PASTA):
    texto = json.dumps(conteudo, ensure_ascii=False, indent=1) + "\n"
    _trocar(pasta / nome, texto, "utf-8")


def gravar_csv(registros, pasta=PASTA):
    """CSV com ponto e vírgula e acentos no formato que o Excel brasileiro lê."""
    colunas = [c for c in CAMPOS if c not in FORA_DO_CSV]
    temporario = pasta / "editais.csv.tmp"
    with temporario.open("w", encoding="utf-8-sig", newline="") as f:
        saida = csv.writer(f, delimiter=";")
        saida.writerow(colunas)
        for r in registros:
            saida.writerow([_celula(r[c]) for c in colunas])
    os.replace(temporario, pasta / "editais.csv")


def _celula(valor):
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "sim" if valor else "não"
    if isinstance(valor, list):
        return ", ".join(str(v) for v in valor)
    return valor


def _trocar(arquivo, texto, codificacao):
    """Grava num temporário e troca, para nunca deixar um arquivo pela metade."""
    temporario = arquivo.with_name(arquivo.name + ".tmp")
    temporario.write_text(texto, encoding=codificacao, newline="\n")
    os.replace(temporario, arquivo)
