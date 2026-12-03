from django.urls import path

from . import views

urlpatterns = [
    # páginas
    path("", views.menu, name="menu"),
    # chat web (formulários HTML, sem JavaScript)
    path("chat/", views.chat, name="chat"),
    path("chat/mensagens/", views.chat_mensagens, name="chat_mensagens"),
    path("chat/enviar/", views.chat_enviar, name="chat_enviar"),
    path("chat/sair/", views.chat_sair, name="chat_sair"),
    path("creditos/", views.creditos, name="creditos"),
    path("instrucoes/", views.instrucoes, name="instrucoes"),
]
