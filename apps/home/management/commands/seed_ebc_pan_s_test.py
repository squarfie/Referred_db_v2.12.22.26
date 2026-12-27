"""Create one explicit, limited demonstration panel without replacing user panels."""
import csv
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.home.models import Antibiotic_List, AntibioticPrintPanel


class Command(BaseCommand):
    help = 'Preview/create an EBC print + PAN-S test panel (not a complete CLSI PAN-S definition).'
    TESTS = ['CIP_NM', 'GEN_NM', 'MEM_NM']

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')

    @transaction.atomic
    def handle(self, *args, **options):
        if AntibioticPrintPanel.objects.filter(scope='ARSP_Group', organism_code__iexact='EBC').exists():
            self.stdout.write('Retained existing EBC panel unchanged. Configure PAN-S in its editor.')
            return
        source = Path(getattr(settings, 'WHONET_RESOURCE_DIR', Path(settings.BASE_DIR) / 'Resources')) / 'Breakpoints.txt'
        try:
            with source.open(encoding='utf-8-sig', newline='') as stream:
                covered = {row['WHONET_TEST'] for row in csv.DictReader(stream, delimiter='\t')
                    if all(row.get(field) == value for field, value in {
                        'GUIDELINES': 'CLSI', 'YEAR': '2026', 'HOST': 'Human',
                        'BREAKPOINT_TYPE': 'Human', 'ORGANISM_CODE': 'EBC',
                        'ORGANISM_CODE_TYPE': 'FAMILY_CODE', 'REFERENCE_TABLE': 'Table 2A-1',
                        'SITE_OF_INFECTION': '', 'TEST_METHOD': 'MIC',
                    }.items())}
        except (OSError, KeyError) as exc:
            raise CommandError(f'Cannot verify local CLSI 2026 coverage: {exc}') from exc
        for test in self.TESTS:
            rows = list(Antibiotic_List.objects.filter(Whonet_Abx=test))
            if test not in covered or len(rows) != 1 or rows[0].Test_Method != 'MIC' or rows[0].Abx_code.upper() != test.split('_')[0]:
                raise CommandError(f'{test}: missing or inconsistent CLSI 2026/catalog reference; nothing created.')
        self.stdout.write('EBC excludes Salmonella/Shigella; required antibiotics: CIP, GEN, MEM (ALL encoded enRIS S).')
        self.stdout.write('Limited demonstration set with local CLSI 2026 breakpoint coverage; not a complete or approved PAN-S definition.')
        if options['apply']:
            panel = AntibioticPrintPanel.objects.create(
                name='TEST EBC PAN-S - CIP + GEN + MEM', scope='ARSP_Group', organism_code='EBC',
                test_codes=self.TESTS, include_rules=['ARSP_Group|EBC'], exclude_rules=[],
                raw_enabled=True, final_enabled=True, active=True, pan_s_enabled=True)
            self.stdout.write(f'Created panel {panel.pk}. No isolate records or tags were changed.')
        else:
            self.stdout.write('Preview only. Use --apply to create this test panel.')
