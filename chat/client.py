"""Cliente de chat em linha de comandos."""
import contextlib
import socket
import threading

from .config import HOST, PORT


class Cliente:
    def __init__(self, host=HOST, port=PORT):
        self.host, self.port, self.ativo = host, port, True

    def receber(self, ficheiro):
        try:
            for linha in ficheiro:
                if texto := linha.strip():
                    destaque = "!!! " if texto.startswith("[ALERTA") else ""
                    print(f"\n{destaque}{texto}\n> ", end="", flush=True)#Mandar a mensagem caso nao tenha nenhum alerta
        except (OSError, ValueError):
            pass
        if self.ativo:
            print("\n[SERVIDOR] Ligação terminada. Prime Enter para sair.")
            self.ativo = False


    def iniciar(self):
        try:
            sock = socket.create_connection((self.host, self.port))#Criar ligacao 
        except OSError as erro:
            #Caso nao criei ligacao
            print(f"[ERRO] Não foi possível ligar a {self.host}:{self.port} ({erro}).\nConfirma que o servidor está a correr.")
            return
        with sock, sock.makefile("r", encoding="utf-8", errors="replace") as ficheiro:
            #Cria o thread com a ligacao
            threading.Thread(target=self.receber, args=(ficheiro,), daemon=True).start()
            try:
                while self.ativo:
                    #Ciclo de envio 
                    msg = input("> ")
                    if self.ativo and msg.strip():
                        sock.sendall(f"{msg}\n".encode())
                        self.ativo = msg.strip().lower() != "exit"
            except (KeyboardInterrupt, EOFError, OSError):
                self.ativo = False
                with contextlib.suppress(OSError):
                    sock.shutdown(socket.SHUT_RDWR)  # desbloqueia a thread que está a ler
        print("Desconectado.")
