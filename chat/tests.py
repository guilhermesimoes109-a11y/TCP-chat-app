from django.test import SimpleTestCase
from django.urls import reverse

from .gdpr_detector import analisar_texto, luhn_valido
from .server import Servidor


class DetetorGDPRTests(SimpleTestCase):
    def test_email(self):
        dados, _ = analisar_texto("escreve para ana@exemplo.pt")
        self.assertIn("email", dados)

    def test_telefone(self):
        dados, _ = analisar_texto("liga 912 345 678")
        self.assertIn("telefone", dados)

    def test_ip(self):
        dados, _ = analisar_texto("o meu ip é 192.168.1.10")
        self.assertIn("ip", dados)

    def test_data_nascimento(self):
        dados, _ = analisar_texto("nasci a 15/03/1999")
        self.assertIn("data_nascimento", dados)

    def test_cartao_luhn(self):
        self.assertTrue(luhn_valido("4539 1488 0343 6467"))
        self.assertFalse(luhn_valido("1234 5678 9012 3456"))
        dados, _ = analisar_texto("cartão 4539 1488 0343 6467")
        self.assertIn("cartao_credito", dados)

    def test_nome_completo(self):
        dados, _ = analisar_texto("Falei com João Silva ontem")
        self.assertIn("nome_completo", dados)

    def test_texto_limpo(self):
        dados, sinais = analisar_texto("bom dia a todos")
        self.assertEqual(dados, [])
        self.assertEqual(sinais, [])

    def test_engenharia_social(self):
        _, sinais = analisar_texto("é urgente, diz-me a password")
        self.assertIn("urgente", sinais)
        self.assertIn("password", sinais)


class RegistoServidorTests(SimpleTestCase):
    def test_nome_invalido_reservado_e_duplicado(self):
        srv = Servidor()
        self.assertIsNotNone(srv.registar(object(), "a"))          # curto demais
        self.assertIsNotNone(srv.registar(object(), "admin"))      # reservado
        self.assertIsNotNone(srv.registar(object(), "x@y.pt"))     # dados pessoais
        self.assertIsNone(srv.registar(object(), "guilherme"))
        self.assertIsNotNone(srv.registar(object(), "Guilherme"))  # já em uso


class PaginasTests(SimpleTestCase):
    def test_paginas_respondem_200(self):
        for nome in ("menu", "chat", "chat_mensagens", "creditos", "instrucoes"):
            with self.subTest(pagina=nome):
                resposta = self.client.get(reverse(nome))
                self.assertEqual(resposta.status_code, 200)

    def test_entrar_sem_nome_mostra_erro(self):
        resposta = self.client.post(reverse("chat"), {"nome": ""})
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Indica um nome de utilizador.")

    def test_enviar_sem_ligacao_volta_ao_chat(self):
        resposta = self.client.post(reverse("chat_enviar"), {"mensagem": "olá"})
        self.assertEqual(resposta.status_code, 302)
