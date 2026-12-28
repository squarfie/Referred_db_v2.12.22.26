from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.receiving import tests as fixtures
from .models import LaboratoryIsolate, LaboratoryBiobank
from .batch_banking import batch_banking_readiness
from .workflow import save_biobank, WorkflowError


class BatchBankingTests(TestCase):
    setUp = fixtures.LaboratoryReceivingWorkspaceTests.setUp
    create_pending_accession = fixtures.LaboratoryReceivingWorkspaceTests.create_pending_accession

    def batch(self):
        accession = self.create_pending_accession()
        now = timezone.now()
        items = [LaboratoryIsolate.objects.create(accession_range=accession, accession_number=number,
            status='id_complete', identification_source='main_lab', approved_organism_code='ECO',
            final_organism='Escherichia coli', id_completed_at=now - timedelta(hours=2),
            final_identified_at=now - timedelta(hours=2), revival_completed_at=now - timedelta(hours=3))
            for number in accession.accession_numbers]
        return accession, items

    def complete(self, item):
        item.status = 'ready_for_biobank'
        item.lyophilization_started_at = timezone.now() - timedelta(hours=1)
        item.lyophilization_completed_at = timezone.now()
        item.save()
        LaboratoryBiobank.objects.update_or_create(isolate=item, defaults={
            'date_harvested': timezone.localdate(), 'date_lyophilized': timezone.localdate(), 'whonet_code': 'ECO'})

    def worksheet(self, **params):
        return self.client.get(reverse('laboratory_receiving_workspace', args=[self.receipt.receiving_id]), params)

    def test_one_button_only_after_all_batch_lyophilization_details_are_saved(self):
        accession, items = self.batch()
        self.complete(items[0])
        page = self.worksheet(final_tab='all')
        self.assertNotContains(page, 'Open batch biobanking')
        self.assertNotContains(page, '>Open Biobanking<')
        self.assertContains(page, f'1 / {len(items)} lyophilization records complete')
        self.assertEqual(next(tab['count'] for tab in page.context['final_tabs'] if tab['key'] == 'biobank'), 0)
        for item in items[1:]:
            self.complete(item)
        page = self.worksheet(final_tab='all')
        self.assertContains(page, 'Open batch biobanking', count=1)
        self.assertContains(page, f'{len(items)} / {len(items)} lyophilization records complete')
        self.assertEqual(self.worksheet(final_tab='in_progress').context['active_final_tab'], 'biobank')
        bank_page = self.client.get(reverse('laboratory_batch_detail', args=[accession.pk]), {'area': 'biobank'})
        self.assertEqual(bank_page.status_code, 200)
        self.assertContains(bank_page, 'Date lyophilized')
        self.assertNotContains(bank_page, 'ID returned / by')

    def test_incomplete_batch_blocks_direct_final_banking_without_changing_storage(self):
        accession, items = self.batch()
        self.complete(items[0])
        with self.assertRaisesMessage(WorkflowError, 'every viable isolate'):
            save_biobank(items[0].pk, {'storage_box': 'BOX', 'box_position': 'A1'}, self.lab_user)
        items[0].refresh_from_db()
        self.assertEqual(items[0].status, 'ready_for_biobank')
        self.assertEqual(items[0].biobank.storage_box, '')
        page = self.client.get(reverse('laboratory_isolate_detail', args=[items[0].pk]))
        self.assertContains(page, 'Continue batch lyophilization')
        self.assertNotContains(page, f'action="{reverse("laboratory_biobank_save", args=[items[0].pk])}"')
        response = self.client.get(reverse('laboratory_batch_detail', args=[accession.pk]), {'area': 'biobank'})
        self.assertEqual(response.status_code, 302)

    def test_banking_proceeds_after_all_are_complete_and_does_not_reopen_lyophilization(self):
        accession, items = self.batch()
        for item in items:
            self.complete(item)
        save_biobank(items[0].pk, {'storage_box': 'BOX', 'box_position': 'A1'}, self.lab_user)
        items[0].refresh_from_db()
        self.assertEqual(items[0].status, 'biobanked')
        self.assertTrue(batch_banking_readiness(accession)['ready'])
        self.assertEqual(batch_banking_readiness(accession)['pending_banking'], len(items) - 1)

    def test_missing_dates_or_missing_accession_records_block_the_batch(self):
        accession, items = self.batch()
        for item in items:
            self.complete(item)
        LaboratoryBiobank.objects.filter(isolate=items[-1]).update(date_lyophilized=None)
        self.assertFalse(batch_banking_readiness(accession)['ready'])
        items[-1].biobank.delete()
        items[-1].delete()
        readiness = batch_banking_readiness(accession)
        self.assertFalse(readiness['ready'])
        self.assertEqual((readiness['completed'], readiness['total']), (len(items) - 1, len(items)))

    def test_non_viable_isolate_is_closed_and_needs_no_lyophilization(self):
        accession, items = self.batch()
        for item in items[:-1]:
            self.complete(item)
        items[-1].status = 'non_viable'
        items[-1].save()
        readiness = batch_banking_readiness(accession)
        self.assertTrue(readiness['ready'])
        self.assertEqual((readiness['completed'], readiness['total']), (len(items) - 1, len(items) - 1))

    def test_completed_storage_corrections_remain_available_with_unfinished_siblings(self):
        accession, items = self.batch()
        self.complete(items[0])
        items[0].status = 'biobanked'
        items[0].biobanked_at = timezone.now()
        items[0].save()
        save_biobank(items[0].pk, {'storage_box': 'CORRECTED', 'box_position': 'A2'}, self.lab_user)
        self.assertEqual(LaboratoryBiobank.objects.get(isolate=items[0]).storage_box, 'CORRECTED')

    def test_both_back_buttons_return_to_the_actual_banking_batch(self):
        accession, items = self.batch()
        for item in items:
            self.complete(item)
        response = self.client.get(reverse('laboratory_isolate_detail', args=[items[-1].pk]), {'area': 'processing'})
        target = reverse('laboratory_batch_detail', args=[accession.pk]) + '?area=biobank'
        self.assertContains(response, f'href="{target}" data-native-navigation', count=2)
        self.assertEqual(self.client.get(target).status_code, 200)

    def test_back_batch_history_keeps_later_stage_isolate_visible_when_batch_incomplete(self):
        accession, items = self.batch()
        self.complete(items[0])
        response = self.client.get(reverse('laboratory_isolate_detail', args=[items[0].pk]), {'area': 'processing'})
        target = response.context['batch_return_url']
        self.assertIn('history=1', target)
        batch = self.client.get(target)
        self.assertContains(batch, items[0].accession_number)
