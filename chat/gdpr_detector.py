"""Deteção de dados pessoais (GDPR) e de engenharia social com expressões regulares."""
import re
from itertools import dropwhile

_PALAVRA = r"[A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]+"
_NOME_RE = re.compile(rf"(?<!\w){_PALAVRA}(?:(?:\s+(?:da|de|do|das|dos))?\s+{_PALAVRA})+")
# Palavras que costumam vir com maiúscula mas não são nomes.
IGNORAR_NOMES = set("bom boa feliz muito obrigado obrigada olá ola até ate viva caro cara estimado estimada bem".split())
PADROES_GDPR = {
    "email": r"(?<![\w.%+-])[\w.%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}",
    "telefone": r"(?<!\d)(?:\+351[\s.-]?)?(?:9[1236]\d|2\d{2})[\s.-]?\d{3}[\s.-]?\d{3}(?!\d)",
    "ip": r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?!\d|\.\d)",
    "data_nascimento": r"(?<!\d)(?:(?:0?[1-9]|[12]\d|3[01])[/.-](?:0?[1-9]|1[0-2])[/.-](?:19|20)\d\d"
                       r"|(?:19|20)\d\d[/.-](?:0[1-9]|1[0-2])[/.-](?:0[1-9]|[12]\d|3[01]))(?!\d)",
}
_CARTAO_RE = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")  # 13 a 19 dígitos
PALAVRAS_SOCIAIS = [
    "password", "palavra-passe", "palavra passe", "pin", "cvv", "código de verificação", "urgente",
    "imediato", "conta suspensa", "confirmar dados", "mbway", "clica aqui", "iban", "não digas a ninguém",
]


def luhn_valido(numero):
    """Algoritmo de Luhn: duplica um em cada dois dígitos, a contar da direita."""
    digitos = [int(c) for c in numero if c.isdigit()][::-1]
    soma = sum(d if i % 2 == 0 else d * 2 - 9 * (d > 4) for i, d in enumerate(digitos))
    return 13 <= len(digitos) <= 19 and soma % 10 == 0


def _e_nome(excerto):
    palavras = dropwhile(lambda p: p.lower() in IGNORAR_NOMES, excerto.split())
    return sum(p[0].isupper() for p in palavras) >= 2


def analisar_texto(texto):
    """Devolve (dados_pessoais, sinais_de_engenharia_social)."""
    dados = [tipo for tipo, padrao in PADROES_GDPR.items() if re.search(padrao, texto)]
    if any(map(luhn_valido, _CARTAO_RE.findall(texto))):
        dados.append("cartao_credito")
    if any(map(_e_nome, _NOME_RE.findall(texto))):
        dados.append("nome_completo")
    sinais = [p for p in PALAVRAS_SOCIAIS if re.search(rf"(?<!\w){re.escape(p)}(?!\w)", texto, re.IGNORECASE)]
    if len(dados) >= 2:
        sinais.append("excesso_dados_pessoais")
    return dados, sinais
