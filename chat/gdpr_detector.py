import re

# --- Nomes completos --------------------------------------------------------
_MAIUSC = "A-ZÁÉÍÓÚÂÊÔÃÕÇ"
_MINUSC = "a-záéíóúâêôãõç"
_PALAVRA = rf"[{_MAIUSC}][{_MINUSC}]+"
_LIGACAO = r"(?:da|de|do|das|dos)"
_NOME_RE = re.compile(
    rf"(?<!\w){_PALAVRA}(?:\s+{_LIGACAO})?\s+{_PALAVRA}"
    rf"(?:(?:\s+{_LIGACAO})?\s+{_PALAVRA})*"
)
# Palavras que costumam vir com maiúscula mas não são nomes (saudações, etc.).
IGNORAR_NOMES = {
    "bom", "boa", "feliz", "muito", "obrigado", "obrigada", "olá", "ola",
    "até", "ate", "viva", "caro", "cara", "estimado", "estimada", "bem",
}

# --- Restantes dados pessoais ----------------------------------------------
PADROES_GDPR = {
    "email": re.compile(r"(?<![\w.%+-])[\w.%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"),
    "telefone": re.compile(
        r"(?<!\d)(?:\+351[\s.-]?)?(?:9[1236]\d|2\d{2})[\s.-]?\d{3}[\s.-]?\d{3}(?!\d)"
    ),
    "ip": re.compile(
        r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}"
        r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?!\d|\.\d)"
    ),
    "data_nascimento": re.compile(
        r"(?<!\d)(?:"
        r"(?:0?[1-9]|[12]\d|3[01])[/.-](?:0?[1-9]|1[0-2])[/.-](?:19|20)\d\d"
        r"|(?:19|20)\d\d[/.-](?:0[1-9]|1[0-2])[/.-](?:0[1-9]|[12]\d|3[01])"
        r")(?!\d)"
    ),
}
_CARTAO_RE = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")  # 13 a 19 dígitos

# --- Engenharia social ------------------------------------------------------
PALAVRAS_SOCIAIS = [
    "password", "palavra-passe", "palavra passe", "pin", "cvv",
    "código de verificação", "urgente", "imediato", "conta suspensa",
    "confirmar dados", "mbway", "clica aqui", "iban", "não digas a ninguém",
]
_GATILHOS_RE = {
    g: re.compile(rf"(?<!\w){re.escape(g)}(?!\w)", re.IGNORECASE)
    for g in PALAVRAS_SOCIAIS
}


def luhn_valido(numero: str) -> bool:
    """Valida um número de cartão com o algoritmo de Luhn (13 a 19 dígitos)."""
    digitos = [int(c) for c in numero if c.isdigit()]
    if not 13 <= len(digitos) <= 19:
        return False
    soma = 0
    for i, d in enumerate(reversed(digitos)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        soma += d
    return soma % 10 == 0


def _tem_cartao(texto: str) -> bool:
    return any(luhn_valido(m.group()) for m in _CARTAO_RE.finditer(texto))


def _tem_nome_completo(texto: str) -> bool:
    """Heurística: duas ou mais palavras seguidas com inicial maiúscula."""
    for m in _NOME_RE.finditer(texto):
        palavras = m.group().split()
        while palavras and palavras[0].lower() in IGNORAR_NOMES:
            palavras.pop(0)
        if sum(1 for p in palavras if p[0].isupper()) >= 2:
            return True
    return False


def detetar_dados_pessoais(texto: str) -> list:
    """Devolve a lista de tipos de dados pessoais encontrados no texto."""
    tipos = [tipo for tipo, rx in PADROES_GDPR.items() if rx.search(texto)]
    if _tem_cartao(texto):
        tipos.append("cartao_credito")
    if _tem_nome_completo(texto):
        tipos.append("nome_completo")
    return tipos


def detetar_engenharia_social(texto: str, dados: list = None) -> list:
    """Devolve os sinais de engenharia social (gatilhos e excesso de dados)."""
    sinais = [g for g, rx in _GATILHOS_RE.items() if rx.search(texto)]
    if dados and len(dados) >= 2:
        sinais.append("excesso_dados_pessoais")
    return sinais


def analisar_texto(texto: str):
    """Analisa uma mensagem e devolve ``(dados_pessoais, sinais_sociais)``."""
    dados = detetar_dados_pessoais(texto)
    sinais = detetar_engenharia_social(texto, dados)
    return dados, sinais
