"""Servidor de chat TCP multiutilizador com deteção de dados pessoais (GDPR).

Cada cliente é tratado numa thread própria. Tipos de mensagem:

* texto normal            -> todos os outros utilizadores
* ``@utilizador texto``   -> mensagem privada
* ``#grupo texto``        -> mensagem para um grupo
* ``/comando``            -> comandos (/ajuda, /utilizadores, /grupos, /grupo ...)
* ``exit``                -> sair

Toda a mensagem passa primeiro pelo detetor GDPR: se contiver dados pessoais
é bloqueada e o remetente recebe um alerta. Nada do conteúdo é guardado.
"""
import re
import socket
import threading

from .config import HOST, MAX_MSG, PORT, configurar_logging, logger
from .gdpr_detector import analisar_texto

NOMES_RESERVADOS = {"servidor", "server", "todos", "admin"}
RE_NOME = re.compile(r"^[\w.-]{2,20}$")
RE_GRUPO = re.compile(r"^[\w-]{2,20}$")

AJUDA = [
    "[SERVIDOR] Comandos disponíveis:",
    "  texto               -> mensagem para todos",
    "  @utilizador texto   -> mensagem privada",
    "  #grupo texto        -> mensagem para um grupo",
    "  /utilizadores       -> lista de utilizadores online",
    "  /grupos             -> lista de grupos",
    "  /grupo criar|entrar|sair <nome>",
    "  exit                -> sair do chat",
]


class Servidor:
    """Servidor de chat com threads, mensagens privadas, grupos e filtro GDPR."""

    def __init__(self, host=HOST, port=PORT):
        self.host, self.port = host, port
        self.clientes = {}      # {conn: nome}
        self.grupos = {}        # {nome_do_grupo: {conn, ...}}
        self.locks_envio = {}   # {conn: Lock}  (evita escritas intercaladas)
        self.lock = threading.Lock()
        self._socket = None
        self._ativo = threading.Event()

    # ------------------------------------------------------------------ envio
    def enviar(self, conn, msg):
        """Envia uma linha a um cliente. Devolve False se a ligação falhou."""
        lock = self.locks_envio.get(conn)
        if lock is None:
            return False
        try:
            with lock:
                conn.sendall((msg + "\n").encode("utf-8"))
            return True
        except OSError:
            return False

    def _enviar_a_todos(self, destinos, msg):
        falhas = [c for c in destinos if not self.enviar(c, msg)]
        for c in falhas:
            self.remover(c)

    def broadcast(self, msg, excluir=None):
        """Envia uma mensagem a todos os clientes registados (menos ``excluir``)."""
        with self.lock:
            destinos = [c for c in self.clientes if c is not excluir]
        self._enviar_a_todos(destinos, msg)

    def procurar(self, nome):
        """Devolve a ligação do utilizador com este nome (sem distinguir maiúsculas)."""
        with self.lock:
            return next((c for c, n in self.clientes.items() if n.lower() == nome.lower()), None)

    # --------------------------------------------------------------- registo
    def registar(self, conn, nome):
        """Regista o nome do utilizador. Devolve uma mensagem de erro ou None."""
        if not RE_NOME.match(nome):
            return "Nome inválido (2-20 caracteres: letras, números, '.', '_' ou '-', sem espaços)."
        if nome.lower() in NOMES_RESERVADOS:
            return "Esse nome está reservado."
        if analisar_texto(nome)[0]:
            return "O nome não pode conter dados pessoais."
        with self.lock:
            if any(n.lower() == nome.lower() for n in self.clientes.values()):
                return "Esse nome já está em uso."
            self.clientes[conn] = nome
        return None

    def pedir_nome(self, conn, ficheiro):
        """Pergunta o nome (até 3 tentativas). Devolve o nome ou None."""
        for _ in range(3):
            self.enviar(conn, "[SERVIDOR] Nome de utilizador:")
            linha = ficheiro.readline()
            if not linha:
                return None
            nome = linha.strip()
            erro = self.registar(conn, nome)
            if erro is None:
                return nome
            self.enviar(conn, f"[ALERTA] {erro}")
        return None

    def remover(self, conn, avisar=True):
        """Remove um cliente (idempotente), fecha a ligação e avisa os restantes."""
        with self.lock:
            nome = self.clientes.pop(conn, None)
            self.locks_envio.pop(conn, None)
            for grupo, membros in list(self.grupos.items()):
                membros.discard(conn)
                if not membros:
                    del self.grupos[grupo]
        try:
            conn.close()
        except OSError:
            pass
        if nome:
            logger.info(f"Desconectado: {nome}")
            if avisar:
                self.broadcast(f"[SERVIDOR] {nome} saiu do chat.")

    # ------------------------------------------------------------ mensagens
    def mensagem_privada(self, conn, nome, msg):
        destino, _, corpo = msg[1:].partition(" ")
        corpo = corpo.strip()
        if not destino or not corpo:
            self.enviar(conn, "[ALERTA] Formato: @utilizador mensagem")
            return
        alvo = self.procurar(destino)
        if alvo is None:
            self.enviar(conn, f"[ALERTA] Utilizador '{destino}' não encontrado.")
        elif alvo is conn:
            self.enviar(conn, "[ALERTA] Não podes enviar mensagens privadas a ti próprio.")
        else:
            nome_alvo = self.clientes.get(alvo, destino)
            self._enviar_a_todos([alvo], f"[PRIVADO de {nome}] {corpo}")
            self.enviar(conn, f"[PRIVADO para {nome_alvo}] {corpo}")

    def mensagem_grupo(self, conn, nome, msg):
        grupo, _, corpo = msg[1:].partition(" ")
        grupo, corpo = grupo.lower(), corpo.strip()
        if not grupo or not corpo:
            self.enviar(conn, "[ALERTA] Formato: #grupo mensagem")
            return
        with self.lock:
            membros = self.grupos.get(grupo)
            destinos = [c for c in membros if c is not conn] if membros and conn in membros else None
        if membros is None:
            self.enviar(conn, f"[ALERTA] O grupo '{grupo}' não existe.")
        elif destinos is None:
            self.enviar(conn, f"[ALERTA] Não pertences ao grupo '{grupo}'. Usa /grupo entrar {grupo}")
        else:
            self._enviar_a_todos(destinos, f"[#{grupo}] {nome}: {corpo}")

    def gerir_grupo(self, conn, nome, acao, grupo):
        """Trata de /grupo criar|entrar|sair <nome>."""
        if not RE_GRUPO.match(grupo):
            self.enviar(conn, "[ALERTA] Nome de grupo inválido (2-20 caracteres, sem espaços).")
            return
        grupo = grupo.lower()
        destinatarios, aviso = [], None
        with self.lock:
            membros = self.grupos.get(grupo)
            if acao == "criar":
                if membros is not None:
                    resposta = f"[ALERTA] O grupo '{grupo}' já existe."
                else:
                    self.grupos[grupo] = {conn}
                    resposta = f"[SERVIDOR] Grupo '{grupo}' criado. Já estás dentro."
                    logger.info(f"Grupo criado: {grupo} por {nome}")
            elif acao == "entrar":
                if membros is None:
                    resposta = f"[ALERTA] O grupo '{grupo}' não existe."
                elif conn in membros:
                    resposta = "[ALERTA] Já estás nesse grupo."
                else:
                    destinatarios = list(membros)
                    membros.add(conn)
                    resposta = f"[SERVIDOR] Entraste no grupo '{grupo}'."
                    aviso = f"[#{grupo}] {nome} entrou no grupo."
            elif acao == "sair":
                if membros is None or conn not in membros:
                    resposta = f"[ALERTA] Não estás no grupo '{grupo}'."
                else:
                    membros.discard(conn)
                    destinatarios = list(membros)
                    if not membros:
                        del self.grupos[grupo]
                    resposta = f"[SERVIDOR] Saíste do grupo '{grupo}'."
                    aviso = f"[#{grupo}] {nome} saiu do grupo."
            else:
                resposta = "[ALERTA] Usa: /grupo criar|entrar|sair <nome>"
        self.enviar(conn, resposta)
        if aviso:
            self._enviar_a_todos(destinatarios, aviso)

    def comando(self, conn, nome, msg):
        """Trata de mensagens que começam por '/'."""
        partes = msg.split()
        cmd = partes[0].lower()
        if cmd == "/ajuda":
            for linha in AJUDA:
                self.enviar(conn, linha)
        elif cmd == "/utilizadores":
            with self.lock:
                nomes = sorted(self.clientes.values(), key=str.lower)
            self.enviar(conn, f"[SERVIDOR] Online ({len(nomes)}): {', '.join(nomes)}")
        elif cmd == "/grupos":
            with self.lock:
                lista = [f"{g} ({len(m)})" for g, m in sorted(self.grupos.items())]
            self.enviar(conn, "[SERVIDOR] Grupos: " + (", ".join(lista) or "nenhum"))
        elif cmd == "/grupo" and len(partes) == 3:
            self.gerir_grupo(conn, nome, partes[1].lower(), partes[2])
        else:
            self.enviar(conn, "[ALERTA] Comando inválido. Usa /ajuda.")

    def processar_mensagem(self, conn, nome, msg):
        """Filtra a mensagem (GDPR/engenharia social) e encaminha-a."""
        dados, sinais = analisar_texto(msg)
        if sinais:
            logger.warning(f"Engenharia social de '{nome}': {', '.join(sinais)}")
        if dados:
            tipos = ", ".join(dados)
            logger.warning(f"Bloqueado (GDPR) de '{nome}': {tipos}")
            self.enviar(conn, f"[ALERTA GDPR] Mensagem bloqueada ({tipos}). Dados não guardados nem reenviados.")
            return

        if msg.startswith("/"):
            self.comando(conn, nome, msg)
        elif msg.startswith("@"):
            self.mensagem_privada(conn, nome, msg)
        elif msg.startswith("#"):
            self.mensagem_grupo(conn, nome, msg)
        else:
            self.broadcast(f"[{nome}] {msg}", excluir=conn)

    # ------------------------------------------------------------- ligações
    def tratar_cliente(self, conn, addr):
        """Corre numa thread por cliente: regista, lê mensagens e limpa no fim."""
        try:
            ficheiro = conn.makefile("r", encoding="utf-8", errors="replace")
            nome = self.pedir_nome(conn, ficheiro)
            if not nome:
                self.enviar(conn, "[SERVIDOR] Não foi possível registar o nome. A terminar ligação.")
                return
            logger.info(f"Conectado: {nome} ({addr[0]}:{addr[1]})")
            self.enviar(conn, f"[SERVIDOR] Bem-vindo, {nome}! Escreve /ajuda para ver os comandos.")
            self.broadcast(f"[SERVIDOR] {nome} entrou no chat.", excluir=conn)

            for linha in ficheiro:
                msg = linha.strip()[:MAX_MSG]
                if not msg:
                    continue
                if msg.lower() == "exit":
                    self.enviar(conn, "[SERVIDOR] Até já!")
                    break
                self.processar_mensagem(conn, nome, msg)
        except (OSError, ValueError):
            pass
        finally:
            self.remover(conn)

    def abrir(self):
        """Abre o socket de escuta (port=0 escolhe uma porta livre)."""
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, self.port))
        srv.listen()
        srv.settimeout(1.0)  # permite que Ctrl+C funcione também no Windows
        self.port = srv.getsockname()[1]
        self._socket = srv
        self._ativo.set()
        logger.info(f"Servidor ativo em {self.host}:{self.port}")

    def servir(self):
        """Aceita ligações até parar(); cada cliente ganha a sua thread."""
        while self._ativo.is_set():
            try:
                conn, addr = self._socket.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with self.lock:
                self.locks_envio[conn] = threading.Lock()
            threading.Thread(target=self.tratar_cliente, args=(conn, addr), daemon=True).start()

    def parar(self):
        """Termina o servidor e fecha todas as ligações."""
        self._ativo.clear()
        with self.lock:
            ligacoes = list(self.locks_envio)
        for conn in ligacoes:
            self.enviar(conn, "[SERVIDOR] Servidor encerrado.")
            self.remover(conn, avisar=False)
        if self._socket:
            try:
                self._socket.close()
            except OSError:
                pass

    def iniciar(self):
        """Arranca o servidor e bloqueia até Ctrl+C."""
        configurar_logging()
        self.abrir()
        try:
            self.servir()
        except KeyboardInterrupt:
            pass
        finally:
            self.parar()
            logger.info("Servidor encerrado.")
