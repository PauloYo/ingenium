"""Critérios objetivos aplicados a cada execução, iguais para as duas abordagens."""

import re

_NUMERO = re.compile(r"\d+(?:[.,]\d+)?")


_PENSAMENTO = re.compile(r"<think>.*?</think>", re.S)


def limpar_resposta(texto):
    """Remove o raciocínio que alguns modelos (qwen3) deixam no texto mesmo com think=false.

    Tira blocos <think>...</think> e, se sobrar um </think> sem abertura,
    tudo o que vem antes dele.
    """
    texto = _PENSAMENTO.sub("", texto or "")
    if "</think>" in texto:
        texto = texto.rsplit("</think>", 1)[1]
    return texto.strip()


def numeros_do_texto(texto):
    return [float(n.replace(",", ".")) for n in _NUMERO.findall(texto or "")]


def numeros_do_resultado(resultado):
    return [v for v in (resultado or {}).values() if isinstance(v, (int, float)) and not isinstance(v, bool)]


def confere(citado, reais, tolerancia=0.05):
    return any(abs(citado - real) <= max(tolerancia * abs(real), 0.06) for real in reais)


def avaliar(pedido, saida, registro):
    executadas = [r for r in registro if r["executada"]]
    recusadas = [r for r in registro if not r["executada"]]
    nomes = [r["nome"] for r in executadas]
    esperado = pedido["esperado"]
    resposta = limpar_resposta(saida["resposta"])

    if esperado is None:
        escolha_correta = not registro
        pediu_esclarecimento = not registro and "?" in resposta
        reflete_real = None
    else:
        escolha_correta = bool(nomes) and set(nomes) == {esperado}
        pediu_esclarecimento = False
        reais = [n for r in executadas for n in numeros_do_resultado(r["resultado"])]
        citados = numeros_do_texto(resposta)
        reflete_real = bool(citados) and bool(reais) and any(confere(c, reais) for c in citados)

    return {
        "resposta_limpa": resposta,
        "raciocinio_vazado": resposta != (saida["resposta"] or "").strip(),
        "ferramentas_executadas": nomes,
        "chamadas_recusadas": [{"nome": r["nome"], "erro": r["erro"]} for r in recusadas],
        "escolha_correta": escolha_correta,
        "pediu_esclarecimento": pediu_esclarecimento,
        "reflete_resultado_real": reflete_real,
    }
