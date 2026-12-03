from django.core.management.base import BaseCommand

from chat.server import Servidor


class Command(BaseCommand):
    help = "Inicia o servidor de chat TCP (Ctrl+C para parar)."

    def handle(self, *args, **options):
        Servidor().iniciar()
