"""Junta os editais recém-capturados com os já guardados, sem duplicar."""
import re
from datetime import date
from difflib import SequenceMatcher

from .util import normalizar

DIAS_HISTORICO = 730
SEMELHANCA = 0.92
# Campos em que a fonte manda. Os demais (IA e revisão) são preservados.
DA_FONTE = (
    "codigo_edital", "titulo", "tema_fonte", "data_publicacao", "prazo",
    "prazo_hora", "situacao_fonte", "link_publico", "hash_texto",
)


def juntar(guardados, textos, capturados, momento):
    """Altera guardados e textos no lugar. Devolve a contagem do que ocorreu."""
    hoje = momento.date().isoformat()
    por_id = {(r["orgao"], r["id_fonte"]): r for r in guardados if r["id_fonte"]}
    por_chave = {r["chave"]: r for r in guardados}
    contagem = {"novos": 0, "alterados": 0, "duplicados": 0, "antigos": 0}

    for novo in capturados:
        texto = novo.pop("_texto")
        velho = por_id.get((novo["orgao"], novo["id_fonte"])) if novo["id_fonte"] else None
        if velho is None and novo["chave"] in por_chave:
            igual = por_chave[novo["chave"]]
            if not novo["id_fonte"]:
                velho = igual
            elif igual["data_publicacao"] == novo["data_publicacao"]:
                contagem["duplicados"] += 1
                continue
            else:  # mesmo título em outra data: é outra edição da chamada
                novo["chave"] += f"|{novo['data_publicacao']}|{novo['id_fonte']}"

        if velho is not None:
            if _atualizar(velho, novo, hoje):
                contagem["alterados"] += 1
            textos[velho["chave"]] = texto
            continue

        if _antigo(novo, momento):
            contagem["antigos"] += 1
            continue
        novo["data_captura"] = novo["data_atualizacao"] = hoje
        guardados.append(novo)
        textos[novo["chave"]] = texto
        por_chave[novo["chave"]] = novo
        if novo["id_fonte"]:
            por_id[(novo["orgao"], novo["id_fonte"])] = novo
        contagem["novos"] += 1
    return contagem


def _antigo(r, momento):
    """Encerrado e publicado há mais de 2 anos: não entra no Radar."""
    if r["status"] == "aberto" or not r["data_publicacao"]:
        return False
    idade = momento.date() - date.fromisoformat(r["data_publicacao"])
    return idade.days > DIAS_HISTORICO


def _atualizar(velho, novo, hoje):
    mudou = [c for c in DA_FONTE if velho[c] != novo[c]]
    if "prazo" in mudou:
        velho["historico_prazo"].append(
            {"de": velho["prazo"], "para": novo["prazo"], "visto_em": hoje}
        )
    for campo in mudou:
        velho[campo] = novo[campo]
    # A modalidade depende do prazo, então acompanha a fonte quando ele muda.
    if "prazo" in mudou:
        velho["modalidade"] = novo["modalidade"]
    if mudou:
        velho["data_atualizacao"] = hoje
    return bool(mudou)


def marcar_parecidos(registros):
    """Só sinaliza duplicatas prováveis. Quem decide é uma pessoa."""
    titulos = [normalizar(r["titulo"]) for r in registros]
    numeros = [re.findall(r"\d+", t) for t in titulos]
    for i, r in enumerate(registros):
        r["possivel_duplicata"] = None
        for j in range(i):
            # Números diferentes (ano, rodada) indicam edições diferentes.
            if numeros[i] != numeros[j]:
                continue
            if SequenceMatcher(None, titulos[i], titulos[j]).ratio() >= SEMELHANCA:
                r["possivel_duplicata"] = registros[j]["chave"]
                break
