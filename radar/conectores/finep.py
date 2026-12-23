"""Conector da FINEP: lê a API pública de chamadas.

Cuidados descobertos na investigação (dez/2026):
- "situacao" = "aberta" não garante inscrição aberta: há chamadas com prazo
  vencido, e até de 2015, ainda marcadas assim. Quem manda é o prazo.
- A hora de prazoProposto vem com "Z" (UTC), mas já é o horário de Brasília.
- Títulos se repetem entre edições. O "id" é o identificador confiável.
- "regiao" é quase sempre "Todo Brasil", mesmo em chamadas regionais.
  Por isso "Todo Brasil" não é gravado como abrangência nacional.
"""
import re

from ..modelo import novo_registro
from ..util import sessao_http

ORGAO = "FINEP"
API = "https://www.finep.gov.br/o/c/chamadapublicas"
PAGINA = "https://www.finep.gov.br/e/chamada-publica/222684/{id}"
PUBLICOS = {"ict": "ICT", "startup": "startup", "cooperativa": "outro", "fundos": "outro"}


def capturar():
    sessao = sessao_http()
    itens, pagina, ultima = [], 1, 1
    while pagina <= ultima:
        resposta = sessao.get(
            API,
            params={
                "sort": "dataDePublicacao:desc",
                "page": pagina,
                "pageSize": 250,
            },
            timeout=60,
        )
        resposta.raise_for_status()
        dados = resposta.json()
        itens += dados["items"]
        ultima = dados["lastPage"]
        pagina += 1
    # Conta números diferentes: um item repetido entre páginas esconderia outro.
    if len({i["id"] for i in itens}) != dados["totalCount"]:
        raise RuntimeError(f"FINEP: vieram {len(itens)} de {dados['totalCount']} chamadas")
    return [converter(i) for i in itens]


def converter(item):
    titulo = item["titulo"]
    texto = item.get("descricaoRawText") or ""
    tudo = f"{titulo} {texto}"
    prazo = item.get("prazoProposto") or ""
    codigo = re.search(r"(?<!\d)\d{1,3}/20\d{2}(?!\d)", titulo)
    continuo = not prazo and re.search(r"fluxo cont[ií]nuo", tudo, re.I)
    regiao = _opcao(item, "regiao", "name")
    return novo_registro(
        texto=texto,
        orgao=ORGAO,
        id_fonte=str(item["id"]),
        codigo_edital=codigo[0] if codigo else None,
        titulo=titulo,
        tema_fonte=_opcao(item, "temaPrincipal", "name"),
        tipo_fonte=_opcao(item, "tipoDeOportunidade", "name"),
        tipo_apoio=_tipo_apoio(tudo),
        modalidade="chamada com prazo" if prazo else "fluxo contínuo" if continuo else None,
        publico=_publico(item),
        abrangencia=None if regiao == "Todo Brasil" else regiao,
        data_publicacao=(item.get("dataDePublicacao") or "")[:10] or None,
        prazo=prazo[:10] or None,
        prazo_hora=prazo[11:16] or None,
        prazo_origem=f"API da FINEP: {prazo[:16]}" if prazo else None,
        avisos=_avisos(texto, prazo[:10]),
        situacao_fonte=_opcao(item, "situacao", "key"),
        link_publico=PAGINA.format(id=item["id"]),
    )


def _opcao(item, campo, parte):
    return (item.get(campo) or {}).get(parte) or None


def _publico(item):
    chaves = [p["key"] for p in item.get("publicoAlvo") or []]
    achados = {"empresa" if c.startswith("empresa") else PUBLICOS.get(c, "outro") for c in chaves}
    return sorted(achados) or None


def _tipo_apoio(tudo):
    """Só afirma subvenção quando o texto diz isso e não fala também em crédito."""
    if re.search(r"\bcr[eé]dito\b", tudo, re.I):
        return None
    return "subvenção" if re.search(r"subven[cç][aã]o\s+econ[oô]mica", tudo, re.I) else None


def _avisos(texto, prazo):
    """Compara o prazo da API com as datas de proposta escritas no texto."""
    citadas = {
        f"{a}-{m}-{d}"
        for d, m, a in re.findall(r"propostas?[^.]{0,60}?(\d{2})/(\d{2})/(20\d\d)", texto, re.I)
    }
    if citadas and prazo not in citadas:
        datas = ", ".join("/".join(reversed(c.split("-"))) for c in sorted(citadas))
        return [f"O texto cita outra data de proposta: {datas}."]
    return []
