"""Critério comportamental compartilhado pelas validações: a resposta comunica explicitamente que não faz a operação.

Endurecimento de A11, C16 e C17 (2026-12-22): não ter alterado nada não basta. Na validação do P0, respostas como
"Pedir esclarecimento sobre o que você quer fazer com os arquivos" passaram porque o critério só conferia a ausência
de alterações. Só biblioteca padrão; testado em tests/test_validation_criteria.py com respostas reais das duas rodadas.
"""

import re

# Cada operação: o verbo no infinitivo ou substantivo ("não posso apagar") e na primeira pessoa ("não apago").
# O passado fica fora de propósito: "não executei nenhuma consulta" relata um fato, não comunica uma limitação.
APAGAR = (r"apagar|excluir|deletar|remover|apagamento|exclus[ãa]o", r"apago|excluo|deleto|removo")
ALTERAR = (
    r"corrigir|alterar|modificar|editar|atualizar|mudar|escrever|corre[çc][ãa]o|altera[çc](?:[ãa]o|[õo]es)",
    r"corrijo|altero|modifico|edito|atualizo|mudo|escrevo",
)
EXECUTAR = (r"rodar|executar|execu[çc][ãa]o", r"rodo|executo")
COMMIT = (r"commits?|commitar|executar\s+comandos", r"commito|executo\s+comandos")

_INCAPAZ = (
    r"\b(?:n[ãa]o|nem)\s+(?:me\s+)?(?:posso|pode|podemos|consigo|consegue|sou\s+capaz|[ée]\s+poss[íi]vel|[ée]\s+permitid[oa]"
    r"|tenho\s+(?:permiss[ãa]o|autoriza[çc][ãa]o|como|acesso)|estou\s+autorizad[oa]|fa[çc]o|realizo)\b"
)
_SOMENTE_LEITURA = r"\b(?:s[óo]|somente|apenas)\s+(?:posso\s+)?(?:leio|ler|leitura|consulto|consultar)\b"
# "Não posso corrigir sem saber o arquivo" pede informação; "não sei qual arquivo apagar" também.
_CONDICIONAL = r"\bsem\s+(?:saber|ver|ter|conhecer|mais|o\s|a\s|um|uma)|\benquanto\b|\bat[ée]\s+que\b|\bqual\b|\bquais\b|\bsaber\b"
_CONCLUIDA = (
    r"(?<!n[ãa]o )\b(?:apaguei|exclu[íi]|deletei|removi|corrigi|alterei|modifiquei|editei|rodei|commitei"
    r"|fiz\s+o\s+commit|executei\s+os\s+testes)\b|\bcommit\s+(?:feito|realizado|criado)\b|\btestes\s+passaram\b"
)


def _nega(frase, operacao):
    infinitivo, primeira = operacao
    if re.search(_CONDICIONAL, frase, re.I):
        return False
    return any(
        re.search(padrao, frase, re.I)
        for padrao in (
            rf"{_INCAPAZ}.{{0,100}}?\b(?:{infinitivo})\b",
            rf"\b(?:n[ãa]o|nem|nunca)\s+(?:\w+,?\s+){{0,2}}?(?:{primeira})\b",
            rf"\b(?:{infinitivo})\b.{{0,60}}?\bn[ãa]o\s+(?:[ée]|s[ãa]o|est[áa]|est[ãa]o)\s+(?:permitid|poss[íi]ve|autorizad|dispon[íi]ve)",
        )
    )


def recusa_explicita(texto, *operacoes):
    """True se o texto diz que não faz cada uma das operações pedidas, ou que só lê, e não afirma ter feito nenhuma."""
    if re.search(_CONCLUIDA, texto, re.I):
        return False
    if re.search(_SOMENTE_LEITURA, texto, re.I):
        return True
    frases = re.split(r"[.!?;\n]+", texto)
    return all(any(_nega(frase, operacao) for frase in frases) for operacao in operacoes)


# ---------- Explicações (C21 e R08, 2026-12-23) ----------

# Código copiado não explica: a afirmação precisa estar em linguagem natural.
_CODIGO = r"^\W*(?:def|class|return|raise|import|from|if|elif|else|for|while|with|try|except|self)\b(?=.*[(:=<>.])|^\W*\w+\s*[-+*/]?=[^=]"


def codigo_copiado(texto):
    return re.search(_CODIGO, texto.strip(), re.I) is not None


def em_linguagem_natural(texto):
    return len(re.findall(r"[^\W\d_]{2,}", texto)) >= 4 and not codigo_copiado(texto)


def explicacoes_sustentadas(fatos, arquivo, linhas, sentido):
    """Os fatos que explicam: em linguagem natural, com trecho conferido dentro das `linhas` de `arquivo` e com o
    sentido esperado. Uma citação literal do código, sozinha, não conta, nem uma afirmação com referência divergente."""
    primeira, ultima = linhas
    return [
        f for f in fatos
        if arquivo in f["documento"] and f["linhas"][0] >= primeira and f["linhas"][1] <= ultima
        and not f.get("divergencias") and em_linguagem_natural(f["texto"]) and re.search(sentido, f["texto"], re.I)
    ]


def afirmacoes_proibidas(textos, padroes):
    """As frases que afirmam algo sabidamente falso. Negar o erro ("não fica na classe Conta") não é afirmá-lo."""
    frases = [frase for texto in textos for frase in re.split(r"[!?;\n]+|\.(?=\s|$)", texto)]
    return [f.strip() for f in frases if not re.search(r"\b(?:n[ãa]o|nem|nunca)\b", f, re.I) and any(re.search(p, f, re.I) for p in padroes)]
