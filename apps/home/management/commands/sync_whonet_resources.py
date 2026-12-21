from django.core.management.base import BaseCommand, CommandError

from apps.home.whonet_resources import synchronize


class Command(BaseCommand):
    help = 'Preview or synchronize the bundled WHONET reference files.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        try:
            digest, counts = synchronize(apply=options['apply'])
        except (OSError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"{'Applied' if options['apply'] else 'Preview'}: {digest}")
        for label, count in counts.items():
            self.stdout.write(f'{label}: {count}')
