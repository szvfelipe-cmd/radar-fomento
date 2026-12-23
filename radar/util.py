"""Funções pequenas usadas por todo o projeto."""
import hashlib
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# Horário de Brasília. Fixo em -3h: o Brasil não tem mais horário de verão.
BRASILIA = timezone(timedelta(hours=-3))
RASTREADORES = {"fbclid", "gclid", "msclkid", "mc_cid", "mc_eid"}


def agora():
    return datetime.now(BRASILIA)


def limpar_espacos(texto):
    return re.sub(r"\s+", " ", texto or "").strip()


def normalizar(texto):
    """Minúsculas, sem acento e sem pontuação. Serve para comparar títulos."""
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c)).lower()
    return " ".join(re.findall(r"[a-z0-9]+", texto))


def normalizar_url(url):
    """Remove da URL os parâmetros de rastreamento (utm etc.)."""
    partes = urlsplit(url.strip())
    query = [
        (k, v)
        for k, v in parse_qsl(partes.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in RASTREADORES
    ]
    return urlunsplit(
        (partes.scheme.lower(), partes.netloc.lower(), partes.path, urlencode(query), "")
    )


def gerar_hash(*textos):
    return hashlib.sha256("\n".join(t or "" for t in textos).encode()).hexdigest()[:16]


def sessao_http():
    """Conexão que tenta de novo sozinha quando o site falha."""
    tentativas = Retry(
        total=4,
        backoff_factor=2,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    sessao = requests.Session()
    sessao.mount("https://", HTTPAdapter(max_retries=tentativas))
    sessao.headers["User-Agent"] = "RadarDeFomento/1.0"
    return sessao
