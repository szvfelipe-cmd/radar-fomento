"""Conector da FINEP: lê a API pública de chamadas.

Cuidados descobertos na investigação (dez/2026):
- "situacao" = "aberta" não garante inscrição aberta: há chamadas com prazo
  vencido, e até de 2015, ainda marcadas assim. Quem manda é o prazo.
- A hora de prazoProposto vem com "Z" (UTC), mas já é o horário de Brasília.
- Títulos se repetem entre edições. O "id" é o identificador confiável.
- "regiao" é quase sempre "Todo Brasil", mesmo em chamadas regionais.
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
    if len(itens) < dados["totalCount"]:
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
        tipo_apoio=(
            "subvenção" if re.search(r"subven[cç][aã]o\s+econ[oô]mica", tudo, re.I) else None
        ),
        modalidade="fluxo contínuo" if continuo else "chamada com prazo",
        publico=_publico(item),
        abrangencia="nacional" if regiao in (None, "Todo Brasil") else regiao,
        data_publicacao=(item.get("dataDePublicacao") or "")[:10] or None,
        prazo=prazo[:10] or None,
        prazo_hora=prazo[11:16] or None,
        situacao_fonte=_opcao(item, "situacao", "key"),
        link_publico=PAGINA.format(id=item["id"]),
    )


def _opcao(item, campo, parte):
    return (item.get(campo) or {}).get(parte) or None


def _publico(item):
    chaves = [p["key"] for p in item.get("publicoAlvo") or []]
    achados = {"empresa" if c.startswith("empresa") else PUBLICOS.get(c, "outro") for c in chaves}
    return sorted(achados) or None
