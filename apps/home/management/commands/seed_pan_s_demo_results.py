"""Explicit synthetic local fixtures for the EBC PAN-S demonstration panel."""
from datetime import date

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test import RequestFactory

from apps.home.models import AntibioticEntry, AntibioticPrintPanel, Batch_Table, Organism_List, Referred_Data
from apps.home.print_panels import PrintPanels
from apps.laboratory.pan_s import automatic_pan_s
from apps.laboratory.referral_monitoring import filters


class Command(BaseCommand):
    help = 'Preview/create four labelled synthetic Raw records for local PAN-S testing.'
    PREFIX = 'TEST-PANS-EBC-2026-'
    MARKER = 'SYNTHETIC PAN-S TEST DATA - NOT PATIENT DATA'
    CASES = {
        'ALL-S': {'CIP': 'S', 'GEN': 'S', 'MEM': 'S'},
        'MISSING': {'CIP': 'S', 'GEN': 'S'},
        'RESISTANT': {'CIP': 'S', 'GEN': 'R', 'MEM': 'S'},
        'AUTO-ONLY': {'CIP': '', 'GEN': '', 'MEM': ''},
    }
    ACCESSIONS = {'ALL-S': 'TEST-CRH-0001', 'MISSING': 'TEST-CRH-0002',
                  'RESISTANT': 'TEST-CRH-0003', 'AUTO-ONLY': 'TEST-CRH-0004'}

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')

    @transaction.atomic
    def handle(self, *args, **options):
        if settings.DATABASES['default'].get('HOST', '') not in ('', 'localhost', '127.0.0.1', '::1'):
            raise CommandError('This synthetic-data command is restricted to a local database.')
        panel = AntibioticPrintPanel.objects.filter(scope='ARSP_Group', organism_code='EBC').first()
        if not panel or not all((panel.active, panel.pan_s_enabled, panel.raw_enabled, panel.final_enabled)):
            raise CommandError('The active EBC PAN-S panel must enable Raw and Final printing.')
        if set(panel.test_codes) != {'CIP_NM', 'GEN_NM', 'MEM_NM'}:
            raise CommandError('Panel requirements changed. This fixture only tests CIP, GEN and MEM; nothing changed.')
        organism = Organism_List.objects.filter(Whonet_Org_Code__iexact='eco').first()
        if not organism or any(PrintPanels(final=final).selected_panel('eco', strict=True) != ('ARSP_Group', 'EBC')
                               for final in (False, True)):
            raise CommandError('ECO is not matched to the EBC panel at both stages; nothing changed.')
        expected_accessions = set(self.ACCESSIONS.values())
        legacy = list(Referred_Data.objects.filter(AccessionNo__in=[self.PREFIX + case for case in self.CASES]).select_for_update())
        if legacy:
            if len(legacy) != 4 or any(row.Comments != self.MARKER for row in legacy) or Referred_Data.objects.filter(AccessionNo__in=expected_accessions).exists():
                raise CommandError('Synthetic accessions are incomplete or collide with existing records; nothing changed.')
            self.stdout.write('Legacy synthetic accession labels will become TEST-CRH-0001 through TEST-CRH-0004.')
            if options['apply']:
                from apps.home_final.models import Final_Data
                from apps.receiving.models import LaboratoryIsolate
                old_codes = [row.AccessionNo for row in legacy]
                if Final_Data.objects.filter(f_AccessionNo__in=old_codes).exists() or LaboratoryIsolate.objects.filter(accession_number__in=old_codes).exists():
                    raise CommandError('Synthetic records are linked to another workflow; no accession labels changed.')
                # The FK targets AccessionNo. Change parent and child keys in the same
                # deferred-constraint transaction; Raw PKs/count adjustments stay intact.
                for row in legacy:
                    new_code = self.ACCESSIONS[row.AccessionNo.removeprefix(self.PREFIX)]
                    AntibioticEntry.objects.filter(ab_idNum_referred_id=row.AccessionNo).update(
                        ab_idNum_referred_id=new_code, ab_AccessionNo=new_code)
                    Referred_Data.objects.filter(pk=row.pk).update(AccessionNo=new_code)
                self.stdout.write('Shortened only the 4 owned synthetic accessions; AST values and count adjustments preserved.')
        existing = list(Referred_Data.objects.filter(AccessionNo__in=expected_accessions))
        if existing and (len(existing) != len(self.CASES) or any(row.Comments != self.MARKER for row in existing)):
            raise CommandError('Reserved test accessions are partly present or have been edited; nothing changed.')
        self.stdout.write('Local synthetic fixtures: year 2026, site CRH (Week 1), organism ECO within EBC.')
        for case, results in self.CASES.items():
            self.stdout.write(f'{self.ACCESSIONS[case]}: {results}; expected PAN-S={case == "ALL-S"}')
        if not options['apply']:
            self.stdout.write('Preview only. No records changed.')
            return
        if not existing:
            if Batch_Table.objects.filter(bat_Batch_Code=self.PREFIX.rstrip('-')).exists():
                raise CommandError('Reserved test batch already exists; nothing changed.')
            batch = Batch_Table.objects.create(bat_Batch_Code=self.PREFIX.rstrip('-'),
                bat_Batch_Name=self.MARKER, bat_SiteCode='CRH',
                bat_Default_Year=date(2026, 1, 1), bat_Referral_Date=date(2026, 6, 1))
            for case, results in self.CASES.items():
                raw = Referred_Data.objects.create(
                    AccessionNo=self.ACCESSIONS[case], Batch_id=batch, Batch_Code=batch.bat_Batch_Code,
                    Batch_Name=self.MARKER, SiteCode='CRH', Referral_Date=date(2026, 6, 1),
                    Default_Year=date(2026, 1, 1), Site_Org=organism.Whonet_Org_Code,
                    Site_OrgName=organism.Organism, ars_OrgCode=organism.Whonet_Org_Code,
                    ars_OrgName=organism.Organism, Patient_ID='SYNTHETIC-NO-PATIENT',
                    First_Name='SYNTHETIC', Last_Name='PAN-S TEST ONLY', Comments=self.MARKER)
                for code, enris in results.items():
                    AntibioticEntry.objects.create(ab_idNum_referred=raw, ab_AccessionNo=raw.AccessionNo,
                        ab_Abx_code=code + '_NM', ab_Abx=code, ab_MIC_enRIS=enris,
                        ab_MIC_RIS='S' if case == 'AUTO-ONLY' else '',
                        ab_Retest_Abx_code=code + '_NM', ab_Retest_Abx=code,
                        ab_Retest_MIC_enRIS=enris,
                        ab_Retest_MIC_RIS='S' if case == 'AUTO-ONLY' else '')
            self.stdout.write('Created 4 synthetic Raw records and 11 antibiotic entries. No receiving records or tags created.')
        else:
            self.stdout.write('Retained existing synthetic fixtures; no records overwritten.')
        for stage in ('referral', 'confirmatory'):
            f = filters(RequestFactory().get('/', {'year': 2026, 'stage': stage, 'site': 'CRH'}))
            _, records = automatic_pan_s(f, use_overrides=False)
            matches = {record['accession'] for record in records
                       if record['accession'] in expected_accessions and record['rule_id'] == f'panel-{panel.pk}'}
            if matches != {self.ACCESSIONS['ALL-S']}:
                raise CommandError(f'{stage}: expected only ALL-S to qualify, found {sorted(matches)}. Transaction rolled back.')
            self.stdout.write(f'{stage} automatic baseline (before saved adjustments): exactly 1 synthetic match ({self.ACCESSIONS["ALL-S"]}); all 3 negative controls excluded.')
