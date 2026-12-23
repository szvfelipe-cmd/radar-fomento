"""Gera o rascunho da edição quinzenal do LinkedIn. Não usa IA.

  python -m radar.edicao

O rascunho vai para edicoes/AAAA-MM-DD.md. Um arquivo que já existe não é
substituído, para não apagar o que você escreveu.
"""
from datetime import date, datetime, timedelta

from . import armazenamento, curadoria
from .util import agora

PASTA = armazenamento.PASTA.parent / "edicoes"
BREVE = 30
QUINZENA = 15
MAX_DESTAQUES = 5


def aberto(r, momento):
    if r["conferido"] or r["status"] != "aberto":
        return False
    if not r["prazo"]:
        return True
    hora = r["hora_limite"] or r["prazo_hora"] or "23:59"
    return datetime.fromisoformat(f"{r['prazo']}T{hora}") >= momento.replace(tzinfo=None)


def br(iso):
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


def item(r, escolha=None, completo=False):
    hora = r["hora_limite"] or r["prazo_hora"]
    prazo = f"até {br(r['prazo'])}" + (f", {hora}" if hora else "") if r["prazo"] else "fluxo contínuo"
    linhas = [f"- **{r['titulo']}** ({r['orgao']}): {prazo}."]
    if completo:
        linhas += [f"  {t}" for t in (r["resumo"], (escolha or {}).get("comentario")) if t]
        if r["valor"]:
            linhas.append(f"  Valor: {r['valor']}.")
    linhas += [f"  Atenção: {a}" for a in [r["alerta"], *(r["avisos"] or [])] if a]
    return "\n".join(linhas + [f"  {r['link_publico']}"])


def montar(registros, escolhas, momento):
    hoje = momento.date()
    abertos = sorted((r for r in registros if aberto(r, momento)), key=lambda r: r["prazo"] or "9")

    def escolha(r):
        return escolhas.get(curadoria.identificar(r), {})

    # Primeiro os que você marcou; depois, os de indústria. "não" tira do destaque.
    destaques = [r for r in abertos if escolha(r).get("destaque")]
    destaques += [r for r in abertos if r["foco_industria"] and escolha(r).get("destaque") is None]
    destaques = destaques[:MAX_DESTAQUES]
    limite = (hoje + timedelta(days=BREVE)).isoformat()
    desde = (hoje - timedelta(days=QUINZENA)).isoformat()
    breve = [r for r in abertos if r["prazo"] and r["prazo"] <= limite]
    nordeste = [r for r in abertos if r["regiao_nordeste"]]
    novos = [r for r in abertos if (r["data_publicacao"] or "") >= desde]
    mudou = [(r, h) for r in abertos for h in r["historico_prazo"][-1:]
             if h["visto_em"] >= desde and h["de"] and h["para"]]

    def secao(titulo, itens, vazio):
        return [f"## {titulo}", "", "\n".join(itens) if itens else vazio, ""]

    texto = [f"# Radar de Fomento: edição de {hoje:%d/%m/%Y}", "",
             "## Leitura estratégica", "", "(escreva aqui)", ""]
    texto += secao("Destaques", [item(r, escolha(r), True) for r in destaques],
                   "(escolha até 5 editais e marque \"sim\" em destaque, na curadoria)")
    texto += secao(f"Fecha nos próximos {BREVE} dias", [item(r) for r in breve], "Nenhum edital.")
    texto += secao("Bahia e Nordeste", [item(r) for r in nordeste], "Nenhum edital.")
    texto += secao(f"Publicados nos últimos {QUINZENA} dias", [item(r) for r in novos], "Nenhum edital.")
    if mudou:
        texto += secao("Prazo alterado", [f"- **{r['titulo']}** ({r['orgao']}): de {br(h['de'])} para {br(h['para'])}."
                                          for r, h in mudou], "")
    citados = {r["chave"]: r for r in destaques + breve + nordeste + novos}.values()
    duvidas = [r for r in citados if r["confianca"] != "confirmado"]
    texto += ["---", "", "## Antes de publicar (apague esta parte)", "",
              "- Abra o edital de cada destaque e confira quem pode participar."]
    texto += [f"- Confira o prazo: {r['titulo']} ({r['confianca'] or 'sem selo'}). {r['link_publico']}" for r in duvidas]
    return "\n".join(texto) + "\n"


def main():
    momento = agora()
    registros = armazenamento.ler("editais.json", [])
    escolhas, problemas = curadoria.ler()
    if problemas:
        raise SystemExit("Corrija antes a curadoria: " + "; ".join(problemas))
    curadoria.aplicar(registros, escolhas)
    arquivo = PASTA / f"{momento:%Y-%m-%d}.md"
    if arquivo.exists():
        raise SystemExit(f"{arquivo.name} já existe. Apague ou renomeie para gerar outro.")
    PASTA.mkdir(exist_ok=True)
    arquivo.write_text(montar(registros, escolhas, momento), encoding="utf-8")
    print(f"Rascunho em edicoes/{arquivo.name}")


if __name__ == "__main__":
    main()
