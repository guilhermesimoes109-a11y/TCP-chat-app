"""Servidor de chat TCP com threads, mensagens privadas, grupos e filtro GDPR."""
import re
import socket
import threading

from .config import HOST, MAX_MSG, PORT, configurar_logging, logger
from .gdpr_detector import analisar_texto

RESERVADOS = {"servidor", "server", "todos", "admin"}
AJUDA = """[SERVIDOR] Comandos disponíveis:
  texto               -> mensagem para todos
  @utilizador texto   -> mensagem privada
  #grupo texto        -> mensagem para um grupo
  /utilizadores       -> lista de utilizadores online
  /grupos             -> lista de grupos
  /grupo criar|entrar|sair <nome>
  exit                -> sair do chat"""


class Servidor:
    def __init__(self, host=HOST, port=PORT):
        self.host, self.port, self.ativo = host, port, False
        self.clientes, self.grupos, self.locks = {}, {}, {}  # {conn: nome}, {grupo: {conn}}, {conn: Lock}
        self.lock = threading.Lock()

#___________________
#Enviar a msg do conn ao server para ser destribuido pelos outros sockets/conn
    def enviar(self, conn, msg):
        try:
            with self.locks[conn]:
                conn.sendall(f"{msg}\n".encode())
            return True
        except (KeyError, OSError):
            return False

#___________________
#Caso algum user se tenha desconectado da rede por exemplo o mesmo irá ser removido
    def difundir(self, destinos, msg):
        for conn in [c for c in destinos if not self.enviar(c, msg)]:
            self.remover(conn)

#___________________
#Excluir o conteudo enviado pelo proprio utilizador para nao o receber e ficar com a ele a duplicar
    def broadcast(self, msg, excluir=None):
        with self.lock:
            destinos = [c for c in self.clientes if c is not excluir]
        self.difundir(destinos, msg)

#___________________
#Registar vai buscar o nome do user e verifica todos os seus parametros
    def registar(self, conn, nome):
        """Regista o nome. Devolve uma mensagem de erro ou None."""
        if not re.fullmatch(r"[\w.-]{2,20}", nome):
            return "Nome inválido (2-20 caracteres: letras, números, '.', '_' ou '-', sem espaços)."
        if nome.lower() in RESERVADOS:
            return "Esse nome está reservado."
        if analisar_texto(nome)[0]:
            return "O nome não pode conter dados pessoais."
        with self.lock:
            if nome.lower() in map(str.lower, self.clientes.values()):
                return "Esse nome já está em uso."
            self.clientes[conn] = nome

#___________________
#Pedir o nome ao user
    def pedir_nome(self, conn, ficheiro):
        for _ in range(3):
            self.enviar(conn, "[SERVIDOR] Nome de utilizador:")
            if not (linha := ficheiro.readline()):
                break
            if not (erro := self.registar(conn, linha.strip())):
                return linha.strip()
            self.enviar(conn, f"[ALERTA] {erro}")

#___________________
#remover a ligacao de users ao server
    def remover(self, conn, avisar=True):
        with self.lock:
            nome = self.clientes.pop(conn, None)
            self.locks.pop(conn, None)
            for membros in self.grupos.values():
                membros.discard(conn)
            self.grupos = {g: m for g, m in self.grupos.items() if m}
        conn.close()
        if nome:
            logger.info(f"Desconectado: {nome}")
            if avisar:
                self.broadcast(f"[SERVIDOR] {nome} saiu do chat.")


    def privada(self, conn, nome, destino, corpo):
        if not destino or not corpo:
            return "[ALERTA] Formato: @utilizador mensagem"
        with self.lock:
            alvo, nome_alvo = next(((c, n) for c, n in self.clientes.items() if n.lower() == destino.lower()), (None, None))
        if alvo is None:
            return f"[ALERTA] Utilizador '{destino}' não encontrado."
        if alvo is conn:
            return "[ALERTA] Não podes enviar mensagens privadas a ti próprio."
        self.difundir([alvo], f"[PRIVADO de {nome}] {corpo}")
        return f"[PRIVADO para {nome_alvo}] {corpo}"

#___________________
#Criacao do grupo privado aparte
    def mensagem_grupo(self, conn, nome, grupo, corpo):
        if not grupo or not corpo:
            return "[ALERTA] Formato: #grupo mensagem"
        with self.lock:
            membros = set(self.grupos.get(grupo, ()))
        if not membros:
            return f"[ALERTA] O grupo '{grupo}' não existe."
        if conn not in membros:
            return f"[ALERTA] Não pertences ao grupo '{grupo}'. Usa /grupo entrar {grupo}"
        self.difundir(membros - {conn}, f"[#{grupo}] {nome}: {corpo}")

#___________________
#Gerir o grupo depois de selecionado os seusparticipantes
    def gerir_grupo(self, conn, nome, acao, grupo):
        if not re.fullmatch(r"[\w-]{2,20}", grupo):
            return "[ALERTA] Nome de grupo inválido (2-20 caracteres, sem espaços)."
        grupo = grupo.lower()
        with self.lock:
            membros = self.grupos.get(grupo, set())
            if acao == "criar":
                if membros:
                    return f"[ALERTA] O grupo '{grupo}' já existe."
                self.grupos[grupo] = {conn}
                logger.info(f"Grupo criado: {grupo} por {nome}")
                return f"[SERVIDOR] Grupo '{grupo}' criado. Já estás dentro."
            if acao == "entrar":
                if not membros:
                    return f"[ALERTA] O grupo '{grupo}' não existe."
                if conn in membros:
                    return "[ALERTA] Já estás nesse grupo."
                outros, verbo, resposta = list(membros), "entrou no", f"[SERVIDOR] Entraste no grupo '{grupo}'."
                membros.add(conn)
            elif acao == "sair":
                if conn not in membros:
                    return f"[ALERTA] Não estás no grupo '{grupo}'."
                membros.remove(conn)
                outros, verbo, resposta = list(membros), "saiu do", f"[SERVIDOR] Saíste do grupo '{grupo}'."
                if not membros:
                    del self.grupos[grupo]
            else:
                return "[ALERTA] Usa: /grupo criar|entrar|sair <nome>"
        self.difundir(outros, f"[#{grupo}] {nome} {verbo} grupo.")
        return resposta

#___________________
#Possiveis comandos 
    def comando(self, conn, nome, partes):
        cmd = partes[0].lower()
        if cmd == "/ajuda":
            return AJUDA
        if cmd == "/utilizadores":
            with self.lock:
                nomes = sorted(self.clientes.values(), key=str.lower)
            return f"[SERVIDOR] Online ({len(nomes)}): {', '.join(nomes)}"
        if cmd == "/grupos":
            with self.lock:
                lista = ", ".join(f"{g} ({len(m)})" for g, m in sorted(self.grupos.items()))
            return f"[SERVIDOR] Grupos: {lista or 'nenhum'}"
        if cmd == "/grupo" and len(partes) == 3:
            return self.gerir_grupo(conn, nome, partes[1].lower(), partes[2])
        return "[ALERTA] Comando inválido. Usa /ajuda."

#___________________
#Utilizar o ficheiro gdpr_detector ou seja o regex
    def processar(self, conn, nome, msg):
        dados, sinais = analisar_texto(msg)
        if sinais:
            logger.warning(f"Engenharia social de '{nome}': {', '.join(sinais)}")
        if dados:
            tipos = ", ".join(dados)
            logger.warning(f"Bloqueado (GDPR) de '{nome}': {tipos}")
            resposta = f"[ALERTA GDPR] Mensagem bloqueada ({tipos}). Dados não guardados nem reenviados."
        elif msg[0] == "/":
            resposta = self.comando(conn, nome, msg.split())
        elif msg[0] in "@#":
            alvo, _, corpo = msg[1:].partition(" ")
            if msg[0] == "@":
                resposta = self.privada(conn, nome, alvo, corpo.strip())
            else:
                resposta = self.mensagem_grupo(conn, nome, alvo.lower(), corpo.strip())
        else:
            return self.broadcast(f"[{nome}] {msg}", excluir=conn)
        if resposta:
            self.enviar(conn, resposta)

#______________________
#Gerir as funcoes possiveis para o user
    def tratar_cliente(self, conn, addr):
        try:
            ficheiro = conn.makefile("r", encoding="utf-8", errors="replace")
            if not (nome := self.pedir_nome(conn, ficheiro)):
                self.enviar(conn, "[SERVIDOR] Não foi possível registar o nome. A terminar ligação.")
                return
            logger.info(f"Conectado: {nome} ({addr[0]}:{addr[1]})")
            self.enviar(conn, f"[SERVIDOR] Bem-vindo, {nome}! Escreve /ajuda para ver os comandos.")
            self.broadcast(f"[SERVIDOR] {nome} entrou no chat.", excluir=conn)
            for linha in ficheiro:
                msg = linha.strip()[:MAX_MSG]
                if msg.lower() == "exit":
                    self.enviar(conn, "[SERVIDOR] Até já!")
                    break
                if msg:
                    self.processar(conn, nome, msg)
        except (OSError, ValueError):
            pass
        finally:
            self.remover(conn)

#_____________________
#Criar a conexao com o server
    def abrir(self):
        """Abre o socket de escuta (port=0 escolhe uma porta livre)."""
        self.socket = socket.create_server((self.host, self.port))
        self.socket.settimeout(1.0)  # permite que Ctrl+C funcione também no Windows
        self.port, self.ativo = self.socket.getsockname()[1], True
        logger.info(f"Servidor ativo em {self.host}:{self.port}")

#_____________________
#Objetivo do thread fazer com que mais do que uma pessoa consigam comunicar com o server 
    def servir(self):
        while self.ativo:
            try:
                conn, addr = self.socket.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with self.lock:
                self.locks[conn] = threading.Lock()
            threading.Thread(target=self.tratar_cliente, args=(conn, addr), daemon=True).start()

#__________________
#Funcao parar
    def parar(self):
        self.ativo = False
        for conn in list(self.locks):
            self.enviar(conn, "[SERVIDOR] Servidor encerrado.")
            self.remover(conn, avisar=False)
        self.socket.close()

#_______________________
#Iniciar o a ligacao entre o server e o nosso socket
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
