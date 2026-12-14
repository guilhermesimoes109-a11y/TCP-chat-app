"""Páginas web e ponte entre o browser e o servidor TCP (sem JavaScript).

O browser não abre sockets TCP, por isso o Django abre uma ligação por separador,
identificada por um token no endereço (?s=...).
"""
import contextlib
import socket
import threading
import time
import uuid
from collections import deque

from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from .config import HOST, MAX_MSG, PORT, configurar_logging
from .server import Servidor
from .textos import CREDITOS, INSTRUCOES

INATIVIDADE_MAX = 30  # segundos sem atualizar até a ligação ser fechada
MAX_HISTORICO = 300  # mensagens guardadas por utilizador
TIPOS = {"[ALERTA": "alerta", "[SERVIDOR]": "servidor", "[PRIVADO": "privado", "[#": "grupo"}  # classes CSS
_sessoes = {}  # {token: Sessao}


def menu(request):
    return render(request, "project_final/index.html")


def creditos(request):
    return render(request, "project_final/page_creditos.html", {"credits_title": "Créditos", "creditos": CREDITOS})


def instrucoes(request):
    return render(request, "project_final/page_instrucoes.html", {"intrucoes_title": "Instruções", "instrucoes": INSTRUCOES})


class Sessao:
    """Ligação TCP de um browser ao servidor de chat."""

    def __init__(self, sock, ficheiro, nome, boas_vindas):
        self.sock, self.nome, self.ativa, self.visto = sock, nome, True, time.monotonic()
        self.historico = deque([(boas_vindas, "servidor")], MAX_HISTORICO)
        threading.Thread(target=self._ler, args=(ficheiro,), daemon=True).start()

    def _ler(self, ficheiro):
        with contextlib.suppress(OSError, ValueError), ficheiro:
            for linha in ficheiro:
                if texto := linha.strip():
                    tipo = next((classe for inicio, classe in TIPOS.items() if texto.startswith(inicio)), "")
                    self.historico.append((texto, tipo))
        self.ativa = False

    def fechar(self):
        with contextlib.suppress(OSError):
            self.sock.shutdown(socket.SHUT_RDWR)  # termina mesmo a ligação
        self.sock.close()


def _ligar():
    """Liga ao servidor TCP; se não estiver a correr, arranca-o dentro do Django."""
    try:
        return socket.create_connection((HOST, PORT), timeout=4)
    except OSError:
        with contextlib.suppress(OSError):
            configurar_logging()
            servidor = Servidor()
            servidor.abrir()
            threading.Thread(target=servidor.servir, daemon=True).start()
        return socket.create_connection((HOST, PORT), timeout=4)


def _entrar(nome):
    """Regista o nome no servidor. Devolve (token, "") ou ("", erro)."""
    try:
        sock = _ligar()
    except OSError:
        return "", f"Não foi possível ligar ao servidor de chat ({HOST}:{PORT}). Confirma que a porta não está ocupada por outro programa."
    ficheiro = sock.makefile("r", encoding="utf-8", errors="replace")
    erro = "Não foi possível registar o nome."
    try:
        sock.sendall(f"{nome}\n".encode())
        for linha in ficheiro:
            if linha.startswith("[ALERTA"):
                erro = linha.strip().split("] ", 1)[-1]
                break
            if "Bem-vindo" in linha:
                sock.settimeout(None)
                token = uuid.uuid4().hex
                _sessoes[token] = Sessao(sock, ficheiro, nome, linha.strip())
                return token, ""
    except OSError:
        erro = "Ligação ao servidor falhou."
    ficheiro.close()
    sock.close()
    return "", erro


def _obter(token):
    if sessao := _sessoes.get(token):
        sessao.visto = time.monotonic()
    return sessao


def _remover(token):
    if sessao := _sessoes.pop(token, None):
        sessao.fechar()


def _limpar_inativas():
    for token, sessao in _sessoes.copy().items():
        if time.monotonic() - sessao.visto > INATIVIDADE_MAX:
            _remover(token)


def _url_sala(token):
    return f"{reverse('chat')}?s={token}"


def chat(request):
    """GET: mostra a entrada ou a sala. POST: entra no chat."""
    contexto = {"max_msg": MAX_MSG, "sala": False}
    if request.method == "POST":
        nome = "".join(request.POST.get("nome", "").splitlines()).strip()
        _limpar_inativas()
        token, erro = _entrar(nome) if nome else ("", "Indica um nome de utilizador.")
        if token:
            return redirect(_url_sala(token))
    else:
        token, erro = request.GET.get("s", ""), ""
        sessao = _obter(token)
        if sessao and sessao.ativa:
            contexto.update(sala=True, nome=sessao.nome, token=token)
        else:
            _remover(token)
            if token or request.GET.get("terminou"):
                erro = "Ligação terminada. Entra de novo."
    return render(request, "project_final/page_chat.html", contexto | {"erro": erro})


@xframe_options_sameorigin
def chat_mensagens(request):
    """Lista de mensagens, numa <iframe> que se recarrega sozinha."""
    token = request.GET.get("s", "")
    sessao = _obter(token)
    _limpar_inativas()
    linhas, ativa, fim = [], False, "Sem ligação ao chat."
    if sessao:
        ativa = sessao.ativa  # lido antes de copiar, para não perder linhas
        linhas = reversed(sessao.historico.copy())  # mais recente primeiro
        fim = "" if ativa else "Ligação terminada. Volta ao chat para entrar de novo."
    if not ativa:
        _remover(token)
    return render(request, "project_final/chat_mensagens.html", {"linhas": linhas, "ativa": ativa, "fim": fim})


@require_POST
def chat_enviar(request):
    """Envia ao servidor uma mensagem, @privado, #grupo ou /comando."""
    token = request.POST.get("s", "")
    sessao = _obter(token)
    if sessao and sessao.ativa:
        texto = " ".join(request.POST.get("mensagem", "").split())[:MAX_MSG]
        try:
            if texto:
                # O servidor não devolve ao remetente as mensagens públicas e de grupo.
                if not texto.startswith(("@", "/")) and texto.lower() != "exit":
                    sessao.historico.append((f"[{sessao.nome}] {texto}", "meu"))
                sessao.sock.sendall(f"{texto}\n".encode())
            return redirect(_url_sala(token))
        except OSError:
            sessao.fechar()
    return redirect(reverse("chat") + "?terminou=1")


@require_POST
def chat_sair(request):
    """Fecha a ligação do utilizador."""
    _remover(request.POST.get("s", ""))
    return redirect("chat")
