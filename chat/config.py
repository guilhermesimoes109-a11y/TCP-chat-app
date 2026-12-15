import logging
from pathlib import Path

HOST = "127.0.0.1"
PORT = 5000
MAX_MSG = 500  # tamanho máximo (caracteres) de uma mensagem

# O ficheiro de log fica na raiz do projeto (junto ao manage.py).
LOG_FILE = Path(__file__).resolve().parent.parent / "chat_seguranca.log"

logger = logging.getLogger("chat_gdpr")
logger.addHandler(logging.NullHandler())  # silencioso até configurar_logging()

#Basicamente a configuracao do ficheiro log que regista tudo o que e feito na nossa webapplication
def configurar_logging():
    if any(isinstance(h, logging.FileHandler) for h in logger.handlers):
        return logger
    logger.setLevel(logging.INFO)
    formato = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    ficheiro = logging.FileHandler(LOG_FILE, encoding="utf-8")
    ficheiro.setFormatter(formato)
    consola = logging.StreamHandler()
    consola.setFormatter(formato)
    logger.addHandler(ficheiro)
    logger.addHandler(consola)
    logger.propagate = False
    return logger
