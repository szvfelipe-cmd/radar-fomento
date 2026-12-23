"""Dá um selo de confiança ao prazo de cada edital aberto. Uso: python -m radar.confianca

Não usa IA. Para cada edital aberto, abre os documentos oficiais e procura o
prazo num SEGUNDO lugar, diferente daquele de onde o conector tirou a data:

- "confirmado": dois lugares oficiais trazem a mesma data de envio;
- "uma fonte só": a data é oficial, mas só foi achada em um lugar;
- "conferir": os lugares discordam, ou não há prazo.

A data só conta quando vem logo depois de algo como "envio da proposta". A mesma
data pode aparecer no documento por outro motivo (resultado, recurso, lei).
No caminho, guarda a hora-limite e etapas anteriores, como cadastro obrigatório.
"""
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import unquote, urljoin

from bs4 import BeautifulSoup
from pypdf import PdfReader

from . import armazenamento
from .modelo import CAMPOS, atualizar_status
from .util import agora, limpar_espacos, sessao_http

logging.getLogger("pypdf").setLevel(logging.CRITICAL)  # avisos de fonte não interessam

MESES = (
    "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro"
).split()
DATA = re.compile(
    r"(?<![\d/.])(\d{1,2})\s*[/.]\s*(\d{1,2})\s*[/.]\s*(20\d\d|\d\d)(?![\d/])"
    rf"|(?<!\d)(\d{{1,2}})º?(?:\s+de\s+|\s*/\s*)({'|'.join(MESES)})(?:\s+de\s+|\s*/\s*|\s+)(20\d\d)",
    re.I,
)
ENVIO = re.compile(
    r"(submiss|envio|inscriç|encaminha|apresentaç|recebimento|preenchimento|conclusão)"
    r"[^;•]{0,90}?(propost|inscriç|formulário|documentaç|projeto)|inscrições"
    r"|propostas?[^;•]{0,40}(encaminhad|enviad|submetid|apresentad|recebid)", re.I)
ANTERIOR = re.compile(
    r"(prazo|até|término|limite)[^;•]{0,60}(cadastr|carta de intenç|manifestaç(ão|ões) de interesse"
    r"|credenciamento prévio)|cadastro d[aeo]s? (entidade|proponente|instituiç|empresa)", re.I)
OUTRA_COISA = re.compile(
    r"resultado|recurso|divulga|homolog|impugna|julgamento|lançamento|disponibiliza|publicação"
    r"|contrataç|a partir d|prestaç|esclarecimento|vigência|avaliação|análise d|seleção d|início"
    r"|\bapós\b|depois d"
    r"|segunda fase|2ª fase|etapa 2|segunda etapa|versões finais|lei n|decreto|resolução", re.I)
HORA = re.compile(r"(?<!\d)(\d{1,2})\s*(?:h|:)\s*(\d\d)?", re.I)
HORA_GERAL = re.compile(
    r"horário limite para (?:a )?(?:envio|submissão)(?: d[aeo]s?)? ?(?:propostas?|proposta)?"
    r"[^.;]{0,40}?(?:até|às|as|encerra)[^.;\d]{0,12}(\d{1,2})\s*(?:h|:)\s*(\d\d)?", re.I)
SEM_PRAZO = re.compile(
    r"resultad|manual|tutorial|minuta|modelo|termo|declaraç|formul|bolsas|webinar|guia|parecer", re.I)
JANELA = 230  # letras lidas antes de cada data
RECENTES = 45  # dias depois do prazo em que ainda procuramos uma prorrogação
MAX_DOCUMENTOS = 10
CONFERIDOS = Path(__file__).with_name("conferidos.json")


# ---------- leitura das datas ----------

def ler_datas(texto):
    """Devolve [(tipo, data, hora, trecho)]; tipo é "envio" ou "anterior"."""
    achados, fim_anterior, inicio = [], 0, 0
    for m in DATA.finditer(texto):
        # O rótulo fica entre a data anterior e esta. Duas datas coladas dividem o
        # rótulo: "de X a Y" ou a data antiga riscada, seguida da nova.
        junto = re.fullmatch(r"\s*(?:\([^)]*\)\s*)?(?:às \d+h\d*\s*)?(?:a|à|até|e)?\s*",
                             texto[fim_anterior:m.start()], re.I)
        if not junto or not achados and not fim_anterior:
            inicio = max(fim_anterior, m.start() - JANELA)
            rotulo_ate = m.start()
        antes = texto[inicio:rotulo_ate]
        fim_anterior = m.end()
        data = _iso(m)
        # Só o pedaço depois do último "outra coisa" descreve esta data.
        cortes = [c.end() for c in OUTRA_COISA.finditer(antes)]
        rotulo = antes[cortes[-1]:] if cortes else antes
        # Em "de X a Y", X é só a abertura: não é prazo nem etapa.
        resto = re.match(r"\s*(?:às \d+h\d*\s*)?(?:a|à|até)\s+", texto[m.end():], re.I)
        abertura = resto and DATA.match(texto, m.end() + resto.end())
        if not data or abertura:
            continue
        if ANTERIOR.search(rotulo):
            tipo = "anterior"
        elif ENVIO.search(rotulo):
            tipo = "envio"
        else:
            continue
        depois = re.match(r"[\s,()–-]*(?:até )?(?:as|às)?\s*(\d{1,2}(?:h|:)\d{0,2})", texto[m.end():m.end() + 25])
        hora = _hora(depois[1]) if depois else _hora(antes[-90:])
        comeco = max(rotulo_ate - len(rotulo), rotulo_ate - 150)
        trecho = limpar_espacos(texto[comeco:m.end() + (len(depois[0]) if depois else 0)])
        achados.append((tipo, data, hora, trecho))
    return achados


def _iso(m):
    dia, mes, ano = (m[1], m[2], m[3]) if m[1] else (m[4], MESES.index(m[5].lower()) + 1, m[6])
    ano = int(ano) + (2000 if len(ano) == 2 else 0)
    try:
        return date(ano, int(mes), int(dia)).isoformat()
    except ValueError:
        return None


def _hora(texto):
    horas = [m for m in HORA.finditer(texto) if int(m[1]) < 24 and int(m[2] or 0) < 60]
    return f"{int(horas[-1][1]):02d}:{horas[-1][2] or '00'}" if horas else None


# ---------- julgamento ----------

def avaliar(r, lugares, hoje, resultados=()):
    """Decide o selo. `lugares` é [(nome, texto)], do mais novo para o mais velho."""
    lido = [(nome, ler_datas(texto), texto) for nome, texto in lugares]
    selo = {
        "confianca": None, "confianca_motivo": None, "confianca_prova": None,
        "hora_limite": None, "etapas_anteriores": [], "encerrado_prova": None, "alerta": None,
    }
    envios = [(d, nome, trecho) for nome, datas, _ in lido for t, d, _, trecho in datas if t == "envio"]
    prazo = r["prazo"]

    if not prazo:
        antigo = (hoje - timedelta(days=180)).isoformat()
        if resultados and r["modalidade"] != "fluxo contínuo":
            selo["encerrado_prova"] = f"A página já publica: {resultados[0]}"
        elif envios and max(envios)[0] < antigo and r["modalidade"] != "fluxo contínuo":
            data, nome, trecho = max(envios)
            selo["encerrado_prova"] = f"{nome}: {trecho}"
        else:
            selo["confianca"] = "conferir"
            selo["confianca_motivo"] = "Não achei o prazo em nenhum documento."
            if envios:
                selo["confianca_motivo"] = f"Sem prazo na fonte, mas {envios[0][1]} diz: {envios[0][2]}"
        return selo

    iguais = [e for e in envios if e[0] == prazo]
    depois = [e for e in envios if e[0] > prazo]
    if iguais:
        selo.update(confianca="confirmado", confianca_motivo="Dois lugares oficiais trazem a mesma data.",
                    confianca_prova=f"{iguais[0][1]}: {iguais[0][2]}")
    elif depois:
        selo.update(confianca="conferir",
                    confianca_motivo=f"O prazo guardado é {_br(prazo)}, mas {depois[0][1]} diz: {depois[0][2]}")
    else:
        motivo = "Só achei a data em um lugar oficial."
        if envios:
            motivo += f" {envios[0][1]} traz uma data anterior: {envios[0][2]}"
        selo.update(confianca="uma fonte só", confianca_motivo=motivo)

    # Hora e etapas: o documento mais novo que traz o prazo. Sem ele, qualquer um.
    base = [d for d in lido if any(t == "envio" and dt == prazo for t, dt, _, _ in d[1])] or lido
    for nome, datas, texto in base + [d for d in lido if d not in base]:
        horas = [h for t, d, h, _ in datas if t == "envio" and d == prazo and h]
        geral = HORA_GERAL.search(texto)
        if horas or geral:
            selo["hora_limite"] = horas[0] if horas else _hora(f"{geral[1]}h{geral[2] or ''}")
            break
    for nome, datas, _ in base:
        etapas = {d: {"data": d, "trecho": trecho, "onde": nome}
                  for t, d, _, trecho in datas if t == "anterior" and d < prazo}
        if etapas:
            selo["etapas_anteriores"] = [etapas[d] for d in sorted(etapas)]
            break
    vencidas = [e for e in selo["etapas_anteriores"] if e["data"] < hoje.isoformat()]
    if vencidas and prazo >= hoje.isoformat():
        selo["alerta"] = (f"Uma etapa anterior já venceu em {_br(vencidas[-1]['data'])}. "
                          "Quem não a cumpriu pode estar fora.")
    elif selo["etapas_anteriores"]:
        selo["alerta"] = f"Há uma etapa antes do prazo final, até {_br(selo['etapas_anteriores'][0]['data'])}."
    return selo


def _br(iso):
    return "/".join(reversed(iso.split("-")))


# ---------- documentos oficiais ----------

def navegador():
    nome = next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chrome"))), None)
    if nome:
        return nome
    achados = sorted(Path("/opt/pw-browsers").glob("chromium-*/*/chrome"))
    return str(achados[-1]) if achados else None


def abrir_no_navegador(url):
    """A FINEP monta a lista de documentos na tela. Abrimos como um visitante comum."""
    chrome = navegador()
    if not chrome:
        raise RuntimeError("Navegador Chrome não encontrado")
    proxy = os.environ.get("HTTPS_PROXY")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as perfil:
        comando = [chrome, "--headless", "--no-sandbox", "--disable-gpu", f"--user-data-dir={perfil}",
                   "--virtual-time-budget=20000", "--dump-dom", url]
        if proxy:
            comando.insert(1, f"--proxy-server={proxy}")
        saida = subprocess.run(comando, capture_output=True, timeout=60)
    return saida.stdout


def documentos(r, sessao, abrir=abrir_no_navegador):
    """Devolve (PDFs [(nome, endereço)], nomes dos documentos de resultado)."""
    url = r["link_publico"]
    if r["orgao"] != "FINEP":
        resposta = sessao.get(url, timeout=40)
        resposta.raise_for_status()
        pagina = BeautifulSoup(resposta.content, "html.parser")
        links = [(_nome(a), urljoin(url, a["href"])) for a in pagina.select("a[href]")
                 if ".pdf" in a["href"].lower() and "whatsapp" not in a["href"] and "sharer" not in a["href"]]
        return links, []
    for _ in range(3):  # às vezes a lista ainda não carregou
        pagina = BeautifulSoup(abrir(url), "html.parser")
        linhas = [l for l in pagina.select("tr") if l.select_one('a[href*="/documents/"]')]
        if linhas:
            break
    if not pagina.find("h1") and "Finep" not in pagina.get_text():
        raise RuntimeError("A página da FINEP não abriu")
    links, resultados = [], []
    for linha in linhas:
        nome = limpar_espacos(linha.get_text(" "))
        if re.match(r"\d\d/\d\d/\d{4} .{0,25}resultado (final|preliminar)", nome, re.I):
            resultados.append(nome)
        pdf = next((a["href"] for a in linha.select("a[href]") if ".pdf" in a["href"].lower()), None)
        if pdf:
            links.append((nome, urljoin(url, pdf)))
    links.sort(key=lambda l: l[0][6:10] + l[0][3:5] + l[0][:2], reverse=True)
    resultados.sort(key=lambda n: n[6:10] + n[3:5] + n[:2], reverse=True)
    return links, resultados


def _nome(a):
    texto = limpar_espacos(a.get_text(" "))
    arquivo = unquote(a["href"].split("?")[0].rsplit("/", 1)[-1])
    return f"{texto} ({arquivo})" if texto else arquivo


def ler_pdf(conteudo):
    if not conteudo.startswith(b"%PDF"):
        return ""
    return limpar_espacos(" ".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(conteudo)).pages))


def verificar(r, texto_guardado, sessao, hoje, documentos=documentos):
    """Junta os lugares independentes da origem do prazo e julga."""
    links, resultados = documentos(r, sessao)
    origem = r["prazo_origem"] or ""
    lugares, vistos, proprio = [], set(), []
    for nome, url in links:
        arquivo = unquote(url.split("?")[0])
        if url in vistos or SEM_PRAZO.search(nome) or len(vistos) >= MAX_DOCUMENTOS:
            continue
        # O regulamento do SENAI reúne muitas chamadas: sem prazo, a data seria de outra.
        if r["orgao"] == "SENAI" and not r["prazo"]:
            continue
        vistos.add(url)
        # O PDF de onde o conector tirou o prazo não pode servir de segunda prova.
        e_a_origem = origem.startswith("PDF") and any(
            p and p in origem for p in {re.sub(r" \([^()]*\)$", "", nome), arquivo.rsplit("/", 1)[-1]})
        try:
            resposta = sessao.get(url, timeout=40)
            resposta.raise_for_status()
            texto = ler_pdf(resposta.content)
        except Exception as erro:  # um PDF com defeito não impede os outros
            print(f"  não li {nome[:60]}: {type(erro).__name__}")
            continue
        if texto:
            (proprio if e_a_origem else lugares).append((f'o documento "{nome}"', texto))
    if origem.startswith(("API", "PDF")):  # nesses casos a página é outro lugar
        # Só o PDF tem texto? Então o texto guardado é o próprio PDF, não a página.
        if r["orgao"] != "BNB":
            lugares.append(("o texto da página", texto_guardado))
    else:
        proprio.append(("a página", texto_guardado))
    selo = avaliar(r, lugares, hoje, resultados)
    # A origem não prova a si mesma, mas pode trazer a hora e as etapas.
    if proprio:
        extra = avaliar(r, proprio, hoje)
        for campo in ("hora_limite", "etapas_anteriores", "alerta"):
            selo[campo] = selo[campo] or extra[campo]
    return selo


# ---------- execução ----------

def executar(pasta=armazenamento.PASTA, verificar=verificar, conferidos=None):
    momento = agora()
    hoje = momento.date()
    registros = [{**CAMPOS, **r} for r in armazenamento.ler("editais.json", [], pasta)]
    textos = armazenamento.ler("textos.json", {}, pasta)
    if conferidos is None:
        conferidos = json.loads(CONFERIDOS.read_text(encoding="utf-8"))
    corte = (hoje - timedelta(days=RECENTES)).isoformat()
    sessao = sessao_http()

    alvos = []
    for r in registros:
        # Conclusão feita à mão ou prova de encerramento valem até o texto da fonte mudar.
        nota = conferidos.get(f"{r['orgao']}|{r['id_fonte']}")
        r["conferido"] = nota["motivo"] if nota and nota["hash_texto"] == r["hash_texto"] and not r["prazo"] else None
        if r["conferido"] or (r["encerrado_prova"] and not r["prazo"]):
            continue
        if r["status"] != "encerrado" or (r["prazo"] and r["prazo"] >= corte):
            alvos.append(r)

    def uma(r):
        try:
            return verificar(r, textos.get(r["chave"], ""), sessao, hoje), None
        except Exception as erro:
            return None, f"{type(erro).__name__}: {erro}"[:160]

    falhas = 0
    with ThreadPoolExecutor(4) as fila:
        for r, (selo, erro) in zip(alvos, fila.map(uma, alvos)):
            if erro:  # site fora do ar: mantém o selo anterior, sem renovar a data
                falhas += 1
                print(f"  sem resposta: {r['titulo'][:60]}: {erro}")
                if not r["confianca"]:
                    r["confianca"] = "conferir"
                    r["confianca_motivo"] = "Ainda não consegui abrir os documentos oficiais."
                continue
            r.update(selo, confianca_em=hoje.isoformat())
    for r in registros:
        atualizar_status(r, momento)

    armazenamento.gravar("editais.json", registros, pasta)
    armazenamento.gravar_csv(registros, pasta)
    (pasta / "para_conferir.md").write_text(relatorio(registros, hoje), encoding="utf-8", newline="\n")
    abertos = [r for r in registros if r["status"] == "aberto"]
    contagem = {s: sum(r["confianca"] == s for r in abertos) for s in ("confirmado", "uma fonte só", "conferir")}
    print(f"Selo: {len(abertos)} abertos, {contagem}, {falhas} sem resposta de {len(alvos)}")
    if alvos and falhas > len(alvos) / 2:
        sys.exit("FALHA: mais da metade dos editais não pôde ser conferida")
    return registros


def pendencias(registros, hoje):
    """O que uma pessoa precisa olhar, e por quê."""
    lista = []
    for r in registros:
        if r["status"] == "a confirmar" and not r["conferido"]:
            lista.append((r, r["confianca_motivo"] or r["conferir"]))
        elif r["status"] == "aberto" and r["confianca"] != "confirmado":
            lista.append((r, r["confianca_motivo"]))
        elif r["status"] == "encerrado" and r["prazo"] and r["confianca"] == "conferir" \
                and r["prazo"] >= (hoje - timedelta(days=RECENTES)).isoformat():
            lista.append((r, f"Pode ter sido prorrogado. {r['confianca_motivo']}"))
    return lista


def relatorio(registros, hoje):
    abertos = [r for r in registros if r["status"] == "aberto"]
    confirmados = sum(r["confianca"] == "confirmado" for r in abertos)
    avisos = [r for r in abertos if r["alerta"]]
    linhas = ["# O que conferir", "",
              f"Atualizado em {_br(hoje.isoformat())}. Este arquivo é refeito a cada captura.", "",
              f"**{confirmados} de {len(abertos)}** editais abertos têm o prazo confirmado em dois lugares oficiais.", ""]
    linhas += ["## Olhe estes", ""]
    linhas += [f"- [{r['orgao']}: {r['titulo']}]({r['link_publico']})"
               f"{' | prazo ' + _br(r['prazo']) if r['prazo'] else ''}. {motivo}"
               for r, motivo in pendencias(registros, hoje)] or ["Nada pendente."]
    linhas += ["", "## Etapas antes do prazo final", ""]
    linhas += [f"- [{r['orgao']}: {r['titulo']}]({r['link_publico']}) | prazo {_br(r['prazo'])}. {r['alerta']} "
               f"Trecho: \"{r['etapas_anteriores'][-1]['trecho']}\"" for r in avisos] or ["Nenhuma."]
    return "\n".join(linhas) + "\n"


if __name__ == "__main__":
    executar()
