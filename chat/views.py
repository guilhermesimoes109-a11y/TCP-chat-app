"""Páginas web e ponte HTTP <-> servidor TCP do chat (sem JavaScript).

O browser não consegue abrir sockets TCP, por isso cada utilizador web ganha
uma ligação TCP aberta pelo Django ao servidor de chat. A página é feita só
com formulários HTML:

* a lista de mensagens vive numa <iframe> (/chat/mensagens/) que se recarrega
  sozinha a cada 2 segundos com <meta http-equiv="refresh">;
* escrever e sair são formulários normais (POST) que voltam à página do chat.

O browser é reconhecido por um cookie com um token aleatório.
"""
import queue
import socket
import threading
import time
import uuid

from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from .config import HOST, MAX_MSG, PORT, configurar_logging
from .server import Servidor
from .textos import CREDITOS, INSTRUCOES

COOKIE = "chat_token"
INATIVIDADE_MAX = 30   # segundos sem a moldura se atualizar até a ligação ser fechada
MAX_HISTORICO = 300    # mensagens guardadas por utilizador (as mais antigas caem)


# ----------------------------------------------------------------- páginas
def menu(request):
    return render(request, "project_final/index.html")


def creditos(request):
    contexto = {"credits_title": "Créditos", "creditos": CREDITOS}
    return render(request, "project_final/page_creditos.html", contexto)


def instrucoes(request):
    contexto = {"intrucoes_title": "Instruções", "instrucoes": INSTRUCOES}
    return render(request, "project_final/page_instrucoes.html", contexto)


# ------------------------------------------------------------ ponte para TCP
def _tipo(linha):
    """Classe CSS de uma linha, consoante o que o servidor enviou."""
    if linha.startswith("[ALERTA"):
        return "alerta"
    if linha.startswith("[SERVIDOR]"):
        return "servidor"
    if linha.startswith("[PRIVADO"):
        return "privado"
    if linha.startswith("[#"):
        return "grupo"
    return ""


class Sessao:
    """Ligação TCP de um browser ao servidor de chat."""

    def __init__(self, sock, nome):
        self.sock = sock
        self.nome = nome
        self.fila = queue.Queue()   # linhas recebidas e ainda não passadas ao histórico
        self.historico = []         # [(texto, tipo)] do mais antigo para o mais recente
        self.lock = threading.Lock()
        self.ativa = True
        self.visto = time.monotonic()
        threading.Thread(target=self._ler, daemon=True).start()

    def _ler(self):
        try:
            with self.sock.makefile("r", encoding="utf-8", errors="replace") as ficheiro:
                for linha in ficheiro:
                    texto = linha.strip()
                    if texto:
                        self.fila.put(texto)
        except (OSError, ValueError):
            pass
        finally:
            self.ativa = False  # só depois de todas as linhas estarem na fila

    def enviar(self, texto):
        self.sock.sendall((texto + "\n").encode("utf-8"))

    def fechar(self):
        self.ativa = False
        try:
            self.sock.close()
        except OSError:
            pass

    def _guardar(self, texto, tipo):
        self.historico.append((texto, tipo))
        del self.historico[:-MAX_HISTORICO]

    def registar_meu(self, texto):
        """Mostra a própria mensagem (o servidor não a devolve ao remetente)."""
        with self.lock:
            self._guardar(texto, "meu")

    def atualizar(self):
        """Passa as linhas novas da fila para o histórico. Devolve se a ligação está ativa."""
        with self.lock:
            ativa = self.ativa  # lido ANTES de esvaziar a fila, para não perder linhas
            while True:
                try:
                    linha = self.fila.get_nowait()
                except queue.Empty:
                    break
                self._guardar(linha, _tipo(linha))
            return ativa

    def linhas(self):
        """Histórico do mais recente para o mais antigo."""
        with self.lock:
            return list(reversed(self.historico))


_sessoes = {}  # {token do browser: Sessao}
_lock = threading.Lock()

_servidor_embutido = None
_servidor_lock = threading.Lock()


def _arrancar_servidor():
    """Arranca o servidor TCP dentro do Django (uma só vez).

    Assim o chat web funciona só com `python manage.py runserver`, sem
    precisar de um segundo terminal com `chat_server`. Devolve False se a
    porta não puder ser aberta.
    """
    global _servidor_embutido
    with _servidor_lock:
        if _servidor_embutido is not None:
            return True
        servidor = Servidor()
        try:
            configurar_logging()
            servidor.abrir()
        except OSError:
            return False
        threading.Thread(target=servidor.servir, daemon=True).start()
        _servidor_embutido = servidor
        return True


def _obter(token):
    with _lock:
        sessao = _sessoes.get(str(token or ""))
    if sessao:
        sessao.visto = time.monotonic()
    return sessao


def _remover(token):
    with _lock:
        sessao = _sessoes.pop(str(token or ""), None)
    if sessao:
        sessao.fechar()


def _limpar_inativas():
    agora = time.monotonic()
    with _lock:
        velhas = [t for t, s in _sessoes.items() if agora - s.visto > INATIVIDADE_MAX]
    for token in velhas:
        _remover(token)


def _ligar(nome):
    """Liga ao servidor e regista o nome. Devolve (sessao, None) ou (None, erro)."""
    sock = None
    for tentativa in range(2):
        try:
            sock = socket.create_connection((HOST, PORT), timeout=3)
            break
        except OSError:
            if tentativa == 0 and not _arrancar_servidor():
                break
    if sock is None:
        return None, (
            f"Não foi possível ligar ao servidor de chat ({HOST}:{PORT}). "
            "Confirma que a porta não está ocupada por outro programa."
        )
    sock.settimeout(None)
    sessao = Sessao(sock, nome)

    try:
        sessao.enviar(nome)
    except OSError:
        sessao.fechar()
        return None, "Ligação ao servidor falhou."

    limite = time.monotonic() + 4
    while time.monotonic() < limite:
        try:
            linha = sessao.fila.get(timeout=0.5)
        except queue.Empty:
            if not sessao.ativa:
                break
            continue
        if "Nome de utilizador" in linha:
            continue  # pedido de nome do servidor, já respondemos
        if linha.startswith("[ALERTA"):
            sessao.fechar()
            return None, linha.split("] ", 1)[-1]
        if "Bem-vindo" in linha:
            sessao.fila.put(linha)  # fica no histórico como boas-vindas
            return sessao, None

    sessao.fechar()
    return None, "Não foi possível registar o nome."


# -------------------------------------------------------------- página do chat
def chat(request):
    """GET: mostra o formulário de entrada ou a sala. POST: entra no chat."""
    token = request.COOKIES.get(COOKIE, "")
    contexto = {"max_msg": MAX_MSG, "erro": "", "sala": False, "nome": ""}

    if request.method == "POST":
        nome = request.POST.get("nome", "").replace("\r", "").replace("\n", "").strip()
        if not nome:
            contexto["erro"] = "Indica um nome de utilizador."
            return render(request, "project_final/page_chat.html", contexto)

        _limpar_inativas()
        _remover(token)
        sessao, erro = _ligar(nome)
        if erro:
            contexto["erro"] = erro
            return render(request, "project_final/page_chat.html", contexto)

        novo = uuid.uuid4().hex
        with _lock:
            _sessoes[novo] = sessao
        resposta = redirect("chat")
        resposta.set_cookie(COOKIE, novo, httponly=True, samesite="Lax")
        return resposta

    sessao = _obter(token)
    if sessao is not None and sessao.ativa:
        contexto.update(sala=True, nome=sessao.nome)
    else:
        if sessao is not None:
            _remover(token)
        if sessao is not None or request.GET.get("terminou"):
            contexto["erro"] = "Ligação terminada. Entra de novo."
    return render(request, "project_final/page_chat.html", contexto)


@xframe_options_sameorigin
def chat_mensagens(request):
    """Lista de mensagens (vive numa <iframe> que se recarrega sozinha)."""
    _limpar_inativas()
    token = request.COOKIES.get(COOKIE, "")
    sessao = _obter(token)
    if sessao is None:
        linhas, ativa, fim = [], False, "Sem ligação ao chat."
    else:
        ativa = sessao.atualizar()
        linhas = sessao.linhas()
        fim = ""
        if not ativa:
            fim = "Ligação terminada. Volta ao chat para entrar de novo."
            _remover(token)
    contexto = {"linhas": linhas, "ativa": ativa, "fim": fim}
    return render(request, "project_final/chat_mensagens.html", contexto)


@require_POST
def chat_enviar(request):
    """Envia uma linha ao servidor (mensagem, @privado, #grupo ou /comando)."""
    sessao = _obter(request.COOKIES.get(COOKIE, ""))
    if sessao is None or not sessao.ativa:
        return redirect(reverse("chat") + "?terminou=1")

    texto = " ".join(request.POST.get("mensagem", "").split())[:MAX_MSG]
    if texto:
        try:
            sessao.enviar(texto)
        except OSError:
            sessao.fechar()
            return redirect(reverse("chat") + "?terminou=1")
        # O servidor não devolve ao remetente as mensagens públicas e de grupo.
        if not texto.startswith(("@", "/")) and texto.lower() != "exit":
            sessao.registar_meu(f"[{sessao.nome}] {texto}")
    return redirect("chat")


@require_POST
def chat_sair(request):
    """Fecha a ligação do utilizador ao servidor."""
    _remover(request.COOKIES.get(COOKIE, ""))
    resposta = redirect("chat")
    resposta.delete_cookie(COOKIE)
    return resposta
