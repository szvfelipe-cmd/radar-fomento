"""Junta os editais recém-capturados com os já guardados, sem duplicar."""
import re
from datetime import date
from difflib import SequenceMatcher

from .util import normalizar

DIAS_HISTORICO = 730
SEMELHANCA = 0.92
# Campos em que a fonte manda. Os demais (IA e revisão) são preservados.
DA_FONTE = (
    "id_fonte", "codigo_edital", "titulo", "tema_fonte", "tipo_fonte",
    "data_publicacao", "prazo", "prazo_hora", "prazo_origem", "situacao_fonte",
    "avisos", "link_publico", "hash_texto",
)

FORA = {"chave", "status", "conferir", "data_captura", "data_atualizacao"}


def juntar(guardados, textos, capturados, momento):
    """Altera guardados e textos no lugar. Devolve a contagem do que ocorreu."""
    hoje = momento.date().isoformat()
    ids_na_fonte = {(n["orgao"], n["id_fonte"]) for n in capturados}
    por_id = {(r["orgao"], r["id_fonte"]): r for r in guardados if r["id_fonte"]}
    por_chave = {r["chave"]: r for r in guardados}
    contagem = {"novos": 0, "alterados": 0, "duplicados": 0, "antigos": 0}

    for novo in capturados:
        texto = novo.pop("_texto")
        velho = por_id.get((novo["orgao"], novo["id_fonte"])) if novo["id_fonte"] else None
        if velho is None and novo["chave"] in por_chave:
            igual = por_chave[novo["chave"]]
            # Sem número, ou o endereço antigo saiu do ar: é o mesmo edital.
            if not novo["id_fonte"] or (igual["orgao"], igual["id_fonte"]) not in ids_na_fonte:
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
            if novo["id_fonte"]:
                por_id[(novo["orgao"], novo["id_fonte"])] = velho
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

    # Nada é apagado: o que saiu do site fica guardado e marcado.
    orgaos = {n["orgao"] for n in capturados}
    for r in guardados:
        if r["orgao"] in orgaos and r["id_fonte"]:
            if (r["orgao"], r["id_fonte"]) in ids_na_fonte:
                r["sumiu_em"] = None
            else:
                r["sumiu_em"] = r["sumiu_em"] or hoje
    return contagem


def _antigo(r, momento):
    """Encerrado e publicado há mais de 2 anos: não entra no Radar."""
    if r["status"] != "encerrado" or not r["data_publicacao"]:
        return False
    idade = momento.date() - date.fromisoformat(r["data_publicacao"])
    return idade.days > DIAS_HISTORICO


def _atualizar(velho, novo, hoje):
    mudou = [c for c in DA_FONTE if velho[c] != novo[c]]
    if "prazo" in mudou:
        velho["historico_prazo"].append(
            {"de": velho["prazo"], "para": novo["prazo"], "visto_em": hoje}
        )
        # O selo valia para o prazo antigo.
        for campo in ("confianca", "confianca_motivo", "confianca_prova", "confianca_em",
                      "hora_limite", "etapas_anteriores", "alerta", "encerrado_prova"):
            velho[campo] = None
    for campo in mudou:
        velho[campo] = novo[campo]
    if "hash_texto" in mudou:
        velho["encerrado_prova"] = None  # o texto mudou: provar de novo
    # Preenche o que estava vazio, sem mexer no que a IA ou você já escreveram.
    for campo, valor in novo.items():
        if velho.get(campo) is None and valor is not None and campo not in FORA:
            velho[campo] = valor
            mudou.append(campo)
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
