"""Textos de instruções e créditos, partilhados pelo menu CLI e pelas páginas web."""

INSTRUCOES = [
    "Web: python manage.py runserver (o servidor de chat arranca sozinho)  |  Terminal (opcional): python manage.py chat_server e, noutro terminal, python manage.py chat_client",
    "Escolhe um nome de utilizador (2-20 caracteres, sem espaços, sem dados pessoais).",
    "Mensagens normais vão para todos; '@utilizador msg' envia privado; '#grupo msg' envia para um grupo.",
    "Grupos: /grupo criar|entrar|sair <nome>, /grupos, /utilizadores e /ajuda.",
    "Dados pessoais (email, telefone, IP, data de nascimento, cartão, nome completo) são bloqueados.",
    "Escreve 'exit' para sair.",
]

CREDITOS = [
    "Projeto: ChatGDPR — Chat TCP com triagem de dados pessoais e engenharia social",
    "Arquitetura de rede: Sockets TCP, multithreading e mensagens públicas, privadas e de grupo",
    "Segurança e privacidade: Expressões regulares (GDPR), deteção de gatilhos sociais e registo em log (chat_seguranca.log)",
    "Desenvolvimento: Guilherme Simões (PIPL0925 — ATEC)",
    "Tecnologias: Python (socket, threading, re, logging) e Django",
]
