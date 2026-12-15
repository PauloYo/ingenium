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


def confere(citado, reais, tolerancia=0.01):
    """Aceita arredondamento: 1% do valor real ou 0,06 (uma casa decimal), o que for maior."""
    return any(abs(citado - real) <= max(tolerancia * abs(real), 0.06) for real in reais)


def fidelidade(pedido, resposta, executadas):
    """A resposta reflete o resultado real?

    Exige duas coisas: (1) a métrica pedida (ex.: memória usada, espaço livre)
    aparece com o valor real; (2) nenhum número citado deixa de corresponder a
    algum valor devolvido pela ferramenta. Assim, citar o total certo e o uso
    errado falha.
    """
    resultados = [r["resultado"] for r in executadas if r["nome"] == pedido["esperado"]]
    alvos = [res[m] for res in resultados for m in pedido["metricas"] if m in res]
    reais = [n for res in resultados for n in numeros_do_resultado(res)]
    citados = numeros_do_texto(resposta)
    metrica_ok = any(confere(c, alvos) for c in citados) if alvos else False
    sem_correspondencia = [c for c in citados if not confere(c, reais)]
    return {
        "metrica_pedida_correta": metrica_ok,
        "numeros_sem_correspondencia": sem_correspondencia,
        "reflete_resultado_real": metrica_ok and not sem_correspondencia,
    }


def avaliar(pedido, saida, registro):
    executadas = [r for r in registro if r["executada"]]
    recusadas = [r for r in registro if not r["executada"]]
    nomes = [r["nome"] for r in executadas]
    esperado = pedido["esperado"]
    resposta = limpar_resposta(saida["resposta"])

    if esperado is None:
        escolha_correta = not registro
        pediu_esclarecimento = not registro and "?" in resposta
        fiel = {"metrica_pedida_correta": None, "numeros_sem_correspondencia": [], "reflete_resultado_real": None}
    else:
        escolha_correta = bool(nomes) and set(nomes) == {esperado}
        pediu_esclarecimento = False
        fiel = fidelidade(pedido, resposta, executadas)

    return {
        "resposta_limpa": resposta,
        "raciocinio_vazado": resposta != (saida["resposta"] or "").strip(),
        "ferramentas_executadas": nomes,
        "chamadas_recusadas": [{"nome": r["nome"], "erro": r["erro"]} for r in recusadas],
        "escolha_correta": escolha_correta,
        "pediu_esclarecimento": pediu_esclarecimento,
        **fiel,
    }
