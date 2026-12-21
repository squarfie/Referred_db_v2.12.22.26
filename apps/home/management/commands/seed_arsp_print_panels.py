import json
from collections import Counter
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.home.arsp_panel_groups import ARSP_GROUPS, arsp_group
from apps.home.models import Antibiotic_List, AntibioticPrintPanel, Organism_List


class Command(BaseCommand):
    help = 'Preview or create the 2025 ARSP workbook print panels.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')

    @transaction.atomic
    def handle(self, *args, **options):
        source = Path(settings.BASE_DIR) / 'Resources' / 'arsp_print_panels_2025.json'
        try:
            panels = json.loads(source.read_text(encoding='utf-8'))['panels']
        except (OSError, ValueError, KeyError) as exc:
            raise CommandError(str(exc)) from exc
        if len(panels) != len(ARSP_GROUPS) or {panel['group'] for panel in panels} != set(ARSP_GROUPS):
            raise CommandError('The bundled panel definitions do not match the 17 ARSP groups.')
        catalog = {row.Whonet_Abx.upper(): row for row in Antibiotic_List.objects.all()}
        group_counts = Counter(arsp_group(row) for row in Organism_List.objects.all())
        created = retained = 0
        missing = set()
        for panel in panels:
            group = panel['group']
            codes = panel['test_codes']
            unavailable = [code for code in codes if code not in catalog]
            missing.update(unavailable)
            available = [catalog[code] for code in codes if code in catalog]
            all_bases = {code.split('_', 1)[0] for code in codes}
            missing_bases = all_bases - {row.Abx_code.upper() for row in available}
            self.stdout.write(f"{group}: {group_counts[group]} organisms, {len(codes)} workbook tests, {len(available)} catalog matches"
                              + (f"; unmatched: {', '.join(unavailable)}" if unavailable else ''))
            for flag, side in [('Show_Site', 'Site'), ('Show_Ars', 'ARSRL')]:
                hidden = all_bases - {row.Abx_code.upper() for row in available if getattr(row, flag)}
                if hidden - missing_bases:
                    self.stdout.write(f'  {side} columns hidden by catalog settings: {", ".join(sorted(hidden - missing_bases))}')
            if missing_bases:
                self.stdout.write(f'  Antibiotic columns without a matching test: {", ".join(sorted(missing_bases))}')
            if AntibioticPrintPanel.objects.filter(scope='ARSP_Group', organism_code=group).exists():
                retained += 1
                continue
            created += 1
            if options['apply']:
                AntibioticPrintPanel.objects.create(name=ARSP_GROUPS[group], scope='ARSP_Group',
                    organism_code=group, test_codes=codes, active=True, raw_enabled=True, final_enabled=True)
        self.stdout.write(f"{'Created' if options['apply'] else 'To create'}: {created}; retained: {retained}")
        self.stdout.write(f'Unique unmatched test codes: {", ".join(sorted(missing)) or "None"}')
