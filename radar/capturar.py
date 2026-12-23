"""Roda a captura. Uso:

  python -m radar.capturar          todas as fontes
  python -m radar.capturar finep    só uma fonte
"""
import sys
import traceback

from . import armazenamento, conectores, curadoria
from .deduplicar import juntar, marcar_parecidos
from .modelo import CAMPOS, atualizar_status
from .util import agora


def conferir_quantidade(quantidade, anterior):
    """Zero ou queda brusca quase sempre é site que mudou, não falta de edital."""
    if quantidade == 0:
        raise RuntimeError("A fonte devolveu zero editais")
    if anterior and quantidade < anterior / 2:
        raise RuntimeError(f"Queda brusca: {quantidade} editais, antes eram {anterior}")


def executar(nomes, pasta=armazenamento.PASTA, carregar=conectores.carregar):
    """Devolve a lista de fontes que falharam ou que pedem revisão."""
    pasta.mkdir(parents=True, exist_ok=True)
    registros = [{**CAMPOS, **r} for r in armazenamento.ler("editais.json", [], pasta)]
    textos = armazenamento.ler("textos.json", {}, pasta)
    estado = armazenamento.ler("estado.json", {}, pasta)
    momento = agora()
    falhas = []

    for nome in nomes:
        situacao = estado.setdefault(nome, {"total_na_fonte": None, "ultimo_sucesso": None})
        situacao["ultima_tentativa"] = momento.isoformat(timespec="minutes")
        try:
            conector = carregar(nome)
            capturados = conector.capturar()
            conferir_quantidade(len(capturados), situacao["total_na_fonte"])
        except Exception as erro:  # uma fonte com erro não pode parar as outras
            traceback.print_exc()
            situacao["erro"] = f"{type(erro).__name__}: {erro}"[:300]
            falhas.append(nome)
            continue
        for r in capturados:
            atualizar_status(r, momento)
        contagem = juntar(registros, textos, capturados, momento)
        situacao.update(
            total_na_fonte=len(capturados),
            ultimo_sucesso=situacao["ultima_tentativa"],
            erro=None,
        )
        print(f"{nome}: {len(capturados)} na fonte, {contagem}")
        # Os dados foram salvos, mas algo no site pede a revisão de uma pessoa.
        situacao["revisar"] = list(getattr(conector, "REVISAR", []))
        if situacao["revisar"]:
            print(*(f"  REVISAR: {motivo}" for motivo in situacao["revisar"]), sep="\n")
            falhas.append(f"{nome} (revisar)")

    # Problema na curadoria avisa, mas não impede de salvar a captura.
    escolhas, problemas = curadoria.ler(pasta)
    problemas += [f"id que não existe: {i}" for i in curadoria.aplicar(registros, escolhas)]
    if problemas:
        print(*(f"  CURADORIA: {p}" for p in problemas), sep="\n")
        falhas.append("curadoria (corrigir)")

    for r in registros:
        atualizar_status(r, momento)
    registros.sort(key=lambda r: (r["data_publicacao"] or "", r["chave"]), reverse=True)
    marcar_parecidos(registros)
    armazenamento.gravar("editais.json", registros, pasta)
    armazenamento.gravar("textos.json", dict(sorted(textos.items())), pasta)
    armazenamento.gravar("estado.json", estado, pasta)
    armazenamento.gravar_csv(registros, pasta)
    abertos = sum(r["status"] == "aberto" for r in registros)
    confirmar = sum(r["status"] == "a confirmar" for r in registros)
    print(f"Total guardado: {len(registros)} editais, {abertos} abertos, {confirmar} a confirmar")
    return falhas


def main():
    disponiveis = conectores.nomes()
    pedidos = sys.argv[1:] or disponiveis
    invalidos = [n for n in pedidos if n not in disponiveis]
    if invalidos:
        sys.exit(f"Fonte desconhecida: {invalidos}. Disponíveis: {disponiveis}")
    falhas = executar(pedidos)
    if falhas:
        sys.exit(f"FALHA nas fontes: {', '.join(falhas)}")


if __name__ == "__main__":
    main()
