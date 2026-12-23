"""O formato de um registro e a regra de aberto/encerrado."""
from datetime import date, datetime

from .util import BRASILIA, gerar_hash, limpar_espacos, normalizar, normalizar_url

# None quer dizer "ainda não sabemos". Muitos campos serão preenchidos pela IA.
CAMPOS = {
    "chave": None,
    "orgao": None,
    "id_fonte": None,  # número do edital no site de origem
    "codigo_edital": None,
    "titulo": None,
    "resumo": None,
    "tema": None,
    "tema_fonte": None,  # tema dado pelo próprio órgão, como pista para a IA
    "tipo_apoio": None,
    "modalidade": None,
    "publico": None,
    "abrangencia": None,
    "origem": "nacional",
    "financiador_pais": None,
    "moeda": "BRL",
    "exige_parceiro_estrangeiro": None,
    "valor": None,
    "data_publicacao": None,
    "prazo": None,  # AAAA-MM-DD
    "prazo_hora": None,  # HH:MM, horário de Brasília
    "historico_prazo": None,  # mudanças de prazo vistas pelo Radar
    "situacao_fonte": None,  # aberta/encerrada, como o órgão informa
    "status": None,
    "conferir": None,  # motivo para uma pessoa conferir o registro
    "possivel_duplicata": None,  # chave de outro registro muito parecido
    "link_publico": None,
    "foco_industria": None,
    "regiao_nordeste": None,
    "revisado": False,
    "hash_texto": None,  # muda quando o título ou o texto mudam
    "data_captura": None,  # primeira vez que o Radar viu o edital
    "data_atualizacao": None,  # última vez que algo mudou
}

DIAS_SEM_PRAZO = 180


def novo_registro(texto="", **valores):
    """Cria um registro completo. O texto do edital viaja junto, em "_texto"."""
    desconhecidos = set(valores) - set(CAMPOS)
    if desconhecidos:
        raise ValueError(f"Campos desconhecidos: {sorted(desconhecidos)}")
    obrigatorios = ("orgao", "titulo", "link_publico")
    faltando = [c for c in obrigatorios if not valores.get(c)]
    if faltando:
        raise ValueError(f"Registro sem {faltando}: {valores.get('id_fonte')}")

    r = {**CAMPOS, "historico_prazo": [], **valores}
    r["titulo"] = limpar_espacos(r["titulo"])
    r["link_publico"] = normalizar_url(r["link_publico"])
    r["chave"] = "|".join(
        (r["orgao"].upper(), r["codigo_edital"] or "", normalizar(r["titulo"]))
    )
    r["_texto"] = limpar_espacos(texto)
    r["hash_texto"] = gerar_hash(r["titulo"], r["_texto"])
    return r


def atualizar_status(r, momento):
    """Define status e conferir. O prazo vale mais do que a situação do site."""
    r["conferir"] = None
    if r["prazo"]:
        limite = datetime.fromisoformat(f"{r['prazo']}T{r['prazo_hora'] or '23:59'}")
        aberto = momento <= limite.replace(tzinfo=BRASILIA)
        if aberto and r["situacao_fonte"] == "encerrada":
            aberto = False
            r["conferir"] = "O site diz encerrada, mas o prazo ainda não venceu."
    elif r["situacao_fonte"] == "encerrada":
        aberto = False
    elif r["modalidade"] == "fluxo contínuo":
        aberto = True
    else:
        r["conferir"] = "Sem prazo informado pela fonte."
        publicado = r["data_publicacao"]
        aberto = bool(publicado) and (
            momento.date() - date.fromisoformat(publicado)
        ).days <= DIAS_SEM_PRAZO
    r["status"] = "aberto" if aberto else "encerrado"
