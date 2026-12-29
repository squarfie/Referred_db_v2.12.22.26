import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.home.arsp_panel_groups import ARSP_GROUPS
from apps.home.models import Antibiotic_List, AntibioticPrintPanel


class Command(BaseCommand):
    help = 'Create missing 2025 CLSI workbook panels for summary testing only.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')

    @transaction.atomic
    def handle(self, *args, **options):
        path = Path(settings.BASE_DIR) / 'Resources' / 'clsi_summary_panels_2025.json'
        definitions = json.loads(path.read_text(encoding='utf-8'))
        catalog = {row.Whonet_Abx.upper(): row for row in Antibiotic_List.objects.filter(
            Test_Method__in=['DISK', 'MIC'])}
        created = 0
        for group, definition in definitions.items():
            if AntibioticPrintPanel.objects.filter(scope='ARSP_Group', organism_code__iexact=group).exists():
                continue
            tests = [catalog[code].Whonet_Abx for code in definition['tests'] if code in catalog]
            bases = {code.split('_')[0] for code in definition['tests']}
            matched = {catalog[code.upper()].Abx_code.upper() for code in tests}
            if not bases or bases != matched:
                raise CommandError(f'{group}: unmatched antibiotics {sorted(bases ^ matched)}')
            if options['apply']:
                AntibioticPrintPanel.objects.create(
                    scope='ARSP_Group', organism_code=group, name=ARSP_GROUPS[group],
                    test_codes=tests, active=True, pan_s_enabled=True, raw_enabled=False,
                    final_enabled=False, pan_s_rules={key: definition[key] for key in ('optional', 'alternatives')},
                )
            created += 1
        self.stdout.write(f"{'Created' if options['apply'] else 'To create'}: {created}; retained: {len(definitions)-created}")
