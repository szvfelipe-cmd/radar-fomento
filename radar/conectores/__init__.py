"""Conectores: um arquivo por fonte.

Para criar uma fonte nova, adicione um arquivo nesta pasta com:
  ORGAO = "NOME"
  def capturar(): devolve uma lista de registros feitos com novo_registro()
O resto do projeto encontra o arquivo sozinho.
"""
import importlib
import pkgutil


def nomes():
    return sorted(m.name for m in pkgutil.iter_modules(__path__))


def carregar(nome):
    return importlib.import_module(f"{__name__}.{nome}")
