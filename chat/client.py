"""Cliente de chat em linha de comandos.

Liga-se ao servidor, mostra as mensagens recebidas (numa thread) e envia o
que o utilizador escreve. Os alertas do servidor (ex.: mensagem bloqueada por
conter dados pessoais) aparecem destacados.
"""
import socket
import threading

from .config import HOST, PORT


class Cliente:
    """Cliente TCP com uma thread para receber e o ciclo principal para enviar."""

    def __init__(self, host=HOST, port=PORT):
        self.host, self.port = host, port
        self.ativo = True


    # Server essencialmente para verificar se o ficheiro contem algum conteudo nele
    def receber(self, ficheiro):
        try:
            for linha in ficheiro:
                texto = linha.strip()
                if not texto:
                    continue
                #so continua caso o user digite algo senao texto = empty ele para esta funcao
                if texto.startswith("[ALERTA"):
                   #Todos os avisos comecam com alerta
                   #forma de distincao
                    print(f"\n!!! {texto}")
                else:
                    print(f"\n{texto}")
                print("> ", end="", flush=True)
        except (OSError, ValueError):
            pass
        finally:
            if self.ativo:
                print("\n[SERVIDOR] Ligação terminada. Prime Enter para sair.")
                self.ativo = False

    def iniciar(self):
        #CRIAR SOCKET
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        #Ligar ao servidor
        try:
            sock.connect((self.host, self.port))
        except OSError as erro:
            print(f"[ERRO] Não foi possível ligar a {self.host}:{self.port} ({erro}).")
            print("Confirma que o servidor está a correr.")
            sock.close()
            return
        #Le o conteudo do ficheiro makefile e guarda como ficheiro
        ficheiro = sock.makefile("r", encoding="utf-8", errors="replace")
        #Executa a funcao receber no ficheiro 
        threading.Thread(target=self.receber, args=(ficheiro,), daemon=True).start()
        try:
            while self.ativo:
                msg = input("> ")
                if not self.ativo:
                    break
                if not msg.strip():
                    continue
                sock.sendall((msg + "\n").encode("utf-8"))
                if msg.strip().lower() == "exit":
                    self.ativo = False
                    break
        #Todos os possiveis metodos de sair estão ai inseridos para desativar
        #Exe ctrl + c
        except (KeyboardInterrupt, EOFError, OSError):
            self.ativo = False
        #Finalizar
        finally:
            try:
                ficheiro.close()
            except OSError:
                pass
            sock.close()
            print("Desconectado.")
