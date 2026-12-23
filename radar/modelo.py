"""O formato de um registro e a regra de status."""
from datetime import datetime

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
    "tipo_fonte": None,  # tipo de apoio nas palavras do órgão
    "tipo_apoio": None,
    "modalidade": None,
    "publico": None,
    "abrangencia": None,
    "origem": None,
    "financiador_pais": None,
    "moeda": None,
    "exige_parceiro_estrangeiro": None,
    "valor": None,
    "data_publicacao": None,
    "prazo": None,  # AAAA-MM-DD
    "prazo_hora": None,  # HH:MM, horário de Brasília
    "prazo_origem": None,  # de onde o prazo saiu, para poder conferir
    "historico_prazo": None,  # mudanças de prazo vistas pelo Radar
    "situacao_fonte": None,  # aberta/encerrada, como o órgão informa
    "status": None,  # aberto, encerrado ou a confirmar
    "avisos": None,  # dúvidas que o conector encontrou
    # Preenchidos por radar/confianca.py, que procura o prazo num segundo lugar oficial.
    "confianca": None,  # confirmado, uma fonte só ou conferir
    "confianca_motivo": None,
    "confianca_prova": None,  # trecho do segundo lugar
    "confianca_em": None,  # última vez que o selo foi refeito
    "hora_limite": None,  # HH:MM, achada nos documentos
    "etapas_anteriores": None,  # ex.: cadastro obrigatório antes da proposta
    "alerta": None,  # aviso sobre etapa anterior
    "encerrado_prova": None,  # prova de que uma chamada sem prazo já fechou
    "conferido": None,  # conclusão de uma pessoa (radar/conferidos.json)
    "sumiu_em": None,  # data em que o edital deixou de aparecer na fonte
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


def novo_registro(texto="", **valores):
    """Cria um registro completo. O texto do edital viaja junto, em "_texto"."""
    desconhecidos = set(valores) - set(CAMPOS)
    if desconhecidos:
        raise ValueError(f"Campos desconhecidos: {sorted(desconhecidos)}")
    obrigatorios = ("orgao", "titulo", "link_publico")
    faltando = [c for c in obrigatorios if not valores.get(c)]
    if faltando:
        raise ValueError(f"Registro sem {faltando}: {valores.get('id_fonte')}")

    r = {**CAMPOS, "historico_prazo": [], "avisos": [], **valores}
    r["titulo"] = limpar_espacos(r["titulo"])
    r["link_publico"] = normalizar_url(r["link_publico"])
    r["chave"] = "|".join(
        (r["orgao"].upper(), r["codigo_edital"] or "", normalizar(r["titulo"]))
    )
    r["_texto"] = limpar_espacos(texto)
    r["hash_texto"] = gerar_hash(r["titulo"], r["_texto"])
    return r


def atualizar_status(r, momento):
    """Define status e conferir. Na dúvida, "a confirmar": o Radar não chuta."""
    motivos = list(r["avisos"])
    if r["sumiu_em"]:
        motivos.append(f"Não aparece mais no site desde {r['sumiu_em']}.")
    encerrada = r["situacao_fonte"] == "encerrada" or bool(r["encerrado_prova"])
    if r["prazo"]:
        limite = datetime.fromisoformat(f"{r['prazo']}T{r['prazo_hora'] or r['hora_limite'] or '23:59'}")
        aberto = momento <= limite.replace(tzinfo=BRASILIA)
        if aberto and encerrada:
            motivos.append("O site diz encerrada, mas o prazo ainda não venceu.")
        r["status"] = "aberto" if aberto and not encerrada else "encerrado"
    elif encerrada:
        r["status"] = "encerrado"
    elif r["situacao_fonte"] == "aberta" and r["modalidade"] == "fluxo contínuo":
        r["status"] = "aberto"
    else:
        r["status"] = "a confirmar"
        motivos.append("A fonte não informa o prazo.")
    r["conferir"] = " ".join(motivos) or None
