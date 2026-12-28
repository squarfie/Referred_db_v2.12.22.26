from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.home.models import Referred_Data
from apps.receiving import test_prebatch as prebatch_fixtures
from apps.receiving.prebatch import endorse_accession_to_dmu, confirm_dmu_accession, create_dmu_batch, prefill_laboratory_ids
from apps.receiving import tests as fixtures
from .models import LaboratoryIsolate, LaboratoryBiobank
from .workflow import save_biobank, correct_lyophilization_dates, WorkflowError
from .storage_mapping import addresses


class IDCarryoverTests(TestCase):
    setUp = prebatch_fixtures.LaboratoryToDMUHandoffTests.setUp
    user = staticmethod(prebatch_fixtures.LaboratoryToDMUHandoffTests.user)

    def ids(self):
        self.isolate.site_organism_code = 'ECO'
        self.isolate.site_organism_name = 'Escherichia coli'
        self.isolate.approved_organism_code = 'KPN'
        self.isolate.final_organism = 'Klebsiella pneumoniae'
        self.isolate.identification_source = 'main_lab'
        self.isolate.final_identified_at = timezone.now()
        self.isolate.save()

    def create_batch(self):
        handoff = endorse_accession_to_dmu(accession_id=self.accession.pk, user=self.lab)
        self.assertFalse(Referred_Data.objects.filter(AccessionNo=self.isolate.accession_number).exists())
        confirm_dmu_accession(handoff_id=handoff.pk, user=self.dmu)
        return create_dmu_batch(handoff_id=handoff.pk, user=self.dmu)

    def test_confirmed_ids_transfer_only_when_dmu_creates_raw(self):
        self.ids()
        result = self.create_batch()
        row = Referred_Data.objects.get(AccessionNo=self.isolate.accession_number)
        self.assertEqual((row.Site_Org, row.Site_OrgName), ('ECO', 'Escherichia coli'))
        self.assertEqual((row.ars_OrgCode, row.ars_OrgName), ('KPN', 'Klebsiella pneumoniae'))
        self.assertEqual(result.lab_id_conflicts, ())
        self.assertIn('Laboratory IDs', self.accession.dmu_handoff.events.order_by('pk').first().remarks)

    def test_provisional_site_id_is_not_copied_as_main_lab_id(self):
        self.ids()
        self.isolate.identification_source = 'site'
        self.isolate.save()
        self.create_batch()
        row = Referred_Data.objects.get(AccessionNo=self.isolate.accession_number)
        self.assertEqual(row.Site_Org, 'ECO')
        self.assertFalse(row.ars_OrgCode)

    def test_existing_dmu_edits_are_preserved_and_conflicts_flagged(self):
        self.ids()
        result = self.create_batch()
        row = Referred_Data.objects.get(AccessionNo=self.isolate.accession_number)
        Referred_Data.objects.filter(pk=row.pk).update(Site_Org='SAL', Site_OrgName='Salmonella spp.', ars_OrgName='')
        conflicts = prefill_laboratory_ids(self.accession, result.batch)
        row.refresh_from_db()
        self.assertEqual((row.Site_Org, row.Site_OrgName), ('SAL', 'Salmonella spp.'))
        self.assertEqual(row.ars_OrgName, 'Klebsiella pneumoniae')
        self.assertEqual(conflicts, (f'{row.AccessionNo} (Site ID)',))

    def test_latest_lab_edit_before_dmu_creation_is_used(self):
        self.ids()
        handoff = endorse_accession_to_dmu(accession_id=self.accession.pk, user=self.lab)
        self.isolate.site_organism_code = 'KPN'
        self.isolate.site_organism_name = 'Klebsiella pneumoniae'
        self.isolate.save()
        confirm_dmu_accession(handoff_id=handoff.pk, user=self.dmu)
        create_dmu_batch(handoff_id=handoff.pk, user=self.dmu)
        self.assertEqual(Referred_Data.objects.get(AccessionNo=self.isolate.accession_number).Site_Org, 'KPN')

    def test_raw_inventory_refresh_includes_existing_and_new_dmu_records(self):
        from .referral_monitoring import summary_data
        self.ids()
        f = {'year':2026, 'stage':'referral', 'site':'PBD', 'week':''}
        Referred_Data.objects.create(AccessionNo='EXISTING-RAW', SiteCode='PBD', Referral_Date=self.accession.date_referred, Site_Org='ECO')
        self.assertEqual(next(row for row in summary_data(f, ['PBD'])[3] if row.get('raw_inventory'))['total'], 1)
        self.create_batch()
        inventory = next(row for row in summary_data(f, ['PBD'])[3] if row.get('raw_inventory'))
        self.assertEqual(inventory['total'], 2)
        self.assertEqual(inventory['rows'][0]['organism'], 'ECO')
        self.assertEqual(inventory['rows'][0]['total'], 2)
        Referred_Data.objects.filter(AccessionNo='EXISTING-RAW').update(Site_Org='KPN')
        inventory = next(row for row in summary_data(f, ['PBD'])[3] if row.get('raw_inventory'))
        self.assertEqual({row['organism']:row['total'] for row in inventory['rows']}, {'ECO':1, 'KPN':1})


class StorageAndDateHistoryTests(TestCase):
    setUp = fixtures.LaboratoryReceivingWorkspaceTests.setUp
    create_pending_accession = fixtures.LaboratoryReceivingWorkspaceTests.create_pending_accession

    def stored(self, position='1'):
        accession = getattr(self, 'accession', None)
        if accession is None:
            self.accession = accession = self.create_pending_accession()
        number = accession.accession_numbers[accession.isolate_records.count()]
        item = LaboratoryIsolate.objects.create(accession_range=accession, accession_number=number,
            status='biobanked', identification_source='main_lab', approved_organism_code='ECO',
            final_organism='Escherichia coli', revival_completed_at=timezone.now()-timedelta(days=3))
        LaboratoryBiobank.objects.create(isolate=item, whonet_code='ECO', lyo_box_name='ECO',
            lyo_box_number='1', lyo_position=position, refrigerator_number='R1', lyo_location='Lab A',
            date_harvested=timezone.localdate()-timedelta(days=2), date_lyophilized=timezone.localdate()-timedelta(days=1))
        return item

    def test_storage_move_records_old_and_new_values_and_editor(self):
        item = self.stored()
        bank = save_biobank(item.pk, {'lyo_position':'2'}, self.lab_user, change_note='Moved to next vial')
        entry = item.record_changes.get()
        self.assertEqual(entry.before, {'lyo_position':'1'})
        self.assertEqual(entry.after, {'lyo_position':'2'})
        self.assertEqual(entry.performed_by, self.lab_user)
        self.assertEqual(entry.note, 'Moved to next vial')
        save_biobank(item.pk, {'lyo_position':'2'}, self.lab_user)
        self.assertEqual(item.record_changes.count(), 1)

    def test_duplicate_position_is_blocked_case_space_and_vial_aliases(self):
        first, second = self.stored('1'), self.stored('2')
        with self.assertRaisesMessage(WorkflowError, first.accession_number):
            save_biobank(second.pk, {'lyo_position':'Vial 01', 'lyo_box_name':' eco ', 'lyo_location':' lab a '}, self.lab_user)
        second.biobank.refresh_from_db()
        self.assertEqual(second.biobank.lyo_position, '2')
        self.assertFalse(second.record_changes.exists())

    def test_shared_position_requires_note_and_retains_audit(self):
        first, second = self.stored('1'), self.stored('2')
        with self.assertRaises(WorkflowError):
            save_biobank(second.pk, {'lyo_position':'1'}, self.lab_user, allow_shared=True)
        save_biobank(second.pk, {'lyo_position':'1'}, self.lab_user, allow_shared=True, change_note='Shared container')
        self.assertEqual(second.record_changes.get().note, 'Shared container')
        response = self.client.get(reverse('laboratory_box_map'))
        self.assertContains(response, first.accession_number)
        self.assertContains(response, second.accession_number)
        self.assertContains(response, 'box-slot occupied conflict')

    def test_same_position_in_another_refrigerator_is_allowed(self):
        self.stored('1')
        second = self.stored('2')
        save_biobank(second.pk, {'lyo_position':'1', 'refrigerator_number':'R2'}, self.lab_user)
        self.assertTrue(second.record_changes.exists())

    def test_simple_date_correction_preserves_workflow_and_original_dates(self):
        item = self.stored()
        original = item.biobank.date_harvested
        new = original-timedelta(days=1)
        bank = correct_lyophilization_dates(item.pk, new.isoformat(), item.biobank.date_lyophilized.isoformat(), self.lab_user)
        item.refresh_from_db()
        self.assertEqual(item.status, 'biobanked')
        self.assertIsNone(item.lyophilization_completed_at)
        audit = item.record_changes.get()
        self.assertEqual(audit.before, {'date_harvested':original.isoformat()})
        self.assertEqual(audit.after, {'date_harvested':new.isoformat()})
        self.assertEqual(audit.note, '')
        page = self.client.get(reverse('laboratory_isolate_detail', args=[item.pk]))
        self.assertContains(page, 'Save dates')
        self.assertContains(page, 'Storage and date history')

    def test_dates_reject_future_reversed_and_pre_receipt_without_mutation(self):
        item = self.stored()
        original = item.biobank.date_harvested
        tomorrow = (timezone.localdate()+timedelta(days=1)).isoformat()
        with self.assertRaises(WorkflowError):
            correct_lyophilization_dates(item.pk, tomorrow, tomorrow, self.lab_user)
        with self.assertRaises(WorkflowError):
            correct_lyophilization_dates(item.pk, timezone.localdate().isoformat(), original.isoformat(), self.lab_user)
        with self.assertRaises(WorkflowError):
            correct_lyophilization_dates(item.pk, '2000-01-01', '2000-01-02', self.lab_user)
        item.biobank.refresh_from_db()
        self.assertEqual(item.biobank.date_harvested, original)
        self.assertFalse(item.record_changes.exists())

    def test_date_correction_requires_lab_permission_and_existing_dates(self):
        item = self.stored()
        with self.assertRaises(WorkflowError):
            correct_lyophilization_dates(item.pk, '2026-11-20', '2026-11-21', None)
        LaboratoryBiobank.objects.filter(isolate=item).update(date_harvested=None)
        with self.assertRaises(WorkflowError):
            correct_lyophilization_dates(item.pk, '2026-11-20', '2026-11-21', self.lab_user)

    def test_date_endpoint_is_post_only_and_requires_no_reason(self):
        item = self.stored()
        url = reverse('laboratory_lyophilization_dates_correct', args=[item.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {'date_harvested':(timezone.localdate()-timedelta(days=3)).isoformat(),
                                              'date_lyophilized':item.biobank.date_lyophilized.isoformat()}).status_code, 302)
        self.assertEqual(item.record_changes.count(), 1)

    def test_box_map_has_81_positions_and_normalizes_full_box_name(self):
        item = self.stored()
        key = list(addresses(item.biobank))[0]['key']
        item.biobank.lyo_box_name, item.biobank.lyo_box_number = 'ECO Box 1', ''
        self.assertEqual(list(addresses(item.biobank))[0]['key'], key)
        response = self.client.get(reverse('laboratory_box_map'))
        self.assertEqual(len(response.context['positions']), 81)
        self.assertContains(response, 'Vial 81')
        self.assertContains(response, item.accession_number)

    def test_letter_positions_are_not_hidden_after_empty_numbered_vials(self):
        item = self.stored('B11')
        response = self.client.get(reverse('laboratory_box_map'))
        self.assertContains(response, 'Position B11')
        self.assertNotContains(response, 'Vial 81')
        self.assertEqual(len(response.context['positions']), 22)
        self.assertEqual(response.context['selected']['columns'], 11)

    def test_storage_page_save_keeps_the_box_map_return_link(self):
        from urllib.parse import urlencode
        item = self.stored()
        origin = reverse('laboratory_box_map') + '?box=test'
        response = self.client.post(reverse('laboratory_biobank_save', args=[item.pk]),
            {'lyo_position':'3', 'storage_page':'1', 'next':origin})
        expected = reverse('laboratory_storage_detail', args=[item.pk]) + '?' + urlencode({'next':origin})
        self.assertEqual(response.url, expected)
        page = self.client.get(expected)
        self.assertContains(page, 'value="3"')
        self.assertContains(page, 'Storage and date history')
