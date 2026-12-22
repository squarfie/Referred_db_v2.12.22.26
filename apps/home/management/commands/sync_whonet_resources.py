import csv
from collections import defaultdict
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.home.whonet_resources import synchronize


class Command(BaseCommand):
    help = 'Preview or synchronize the bundled WHONET reference files.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--review-dir', type=Path, help='Export read-only review CSV files.')

    def handle(self, *args, **options):
        directory = options['review_dir']
        if directory is not None and options['apply']:
            raise CommandError('--review-dir cannot be combined with --apply.')
        review = defaultdict(list) if directory is not None else None
        try:
            digest, counts = synchronize(apply=options['apply'], review=review)
            if directory is not None:
                directory.mkdir(parents=True, exist_ok=True)
                for category in ('new_antibiotics', 'ambiguous_antibiotics', 'breakpoint_differences',
                                 'unmatched_breakpoints', 'new_breakpoints', 'new_organisms', 'ambiguous_organisms', 'ambiguous_breakpoints'):
                    rows = review[category]
                    fields = list(dict.fromkeys(key for row in rows for key in row)) or ['status']
                    with (directory / f'whonet_{category}.csv').open('w', encoding='utf-8-sig', newline='') as stream:
                        writer = csv.DictWriter(stream, fieldnames=fields)
                        writer.writeheader()
                        writer.writerows(rows)
                self.stdout.write(f'Review files: {directory.resolve()}')
        except (OSError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"{'Applied' if options['apply'] else 'Preview'}: {digest}")
        for label, count in counts.items():
            self.stdout.write(f'{label}: {count}')
