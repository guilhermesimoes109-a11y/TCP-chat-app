from django.core.management.base import BaseCommand

from chat.client import Cliente


class Command(BaseCommand):
    help = "Abre um cliente de chat no terminal (um por terminal)."

    def handle(self, *args, **options):
        Cliente().iniciar()
