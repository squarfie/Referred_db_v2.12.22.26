from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.contrib.auth.models import Group

from apps.home.models import Organism_List
from apps.receiving import tests as fixtures
from .models import LaboratoryIsolate
from .workflow import transition_batch, record_revival_outcome


class WorkflowStreamliningTests(TestCase):
    setUp = fixtures.LaboratoryReceivingWorkspaceTests.setUp
    create_pending_accession = fixtures.LaboratoryReceivingWorkspaceTests.create_pending_accession

    def pending(self):
        accession = self.create_pending_accession()
        self.receipt.lab_date_received = timezone.localdate() - timedelta(days=1)
        self.receipt.save(update_fields=['lab_date_received'])
        transition_batch(accession.pk, 'prepare', self.lab_user)
        Organism_List.objects.get_or_create(Whonet_Org_Code='eco', defaults={'Organism': 'Escherichia coli'})
        return accession

    def payload(self):
        now = timezone.now()
        return {'status': 'revived', 'started_at': (now - timedelta(hours=2)).isoformat(),
                'completed_at': (now - timedelta(hours=1)).isoformat(),
                'site_organism_code': 'eco', 'site_organism_name': 'Escherichia coli'}

    def test_prepare_opens_first_entry_form_and_remains_idempotent(self):
        accession = self.create_pending_accession()
        url = reverse('laboratory_batch_transition', args=[accession.pk, 'prepare'])
        for _ in range(2):
            response = self.client.post(url)
            first = accession.isolate_records.order_by('accession_number', 'pk').first()
            self.assertEqual(response.url, reverse('laboratory_isolate_detail', args=[first.pk]) + '#revival')
            self.assertEqual(accession.isolate_records.count(), accession.isolate_count)
            self.assertIsNone(first.revival_started_at)
            self.assertIsNone(first.endorsed_at)

    def test_save_site_id_and_revival_together_then_next_without_endorsing(self):
        accession = self.pending()
        first, second = list(accession.isolate_records.order_by('accession_number'))[:2]
        response = self.client.post(reverse('laboratory_revival_outcome', args=[first.pk]),
            {**self.payload(), 'after_save': 'next'})
        self.assertEqual(response.url, reverse('laboratory_isolate_detail', args=[second.pk]) + '#revival')
        first.refresh_from_db()
        self.assertEqual(first.status, 'revived')
        self.assertEqual(first.site_organism_code.upper(), 'ECO')
        self.assertIsNotNone(first.revival_completed_at)
        self.assertIsNone(first.endorsed_at)
        self.assertEqual(second.status, 'revival_pending')

    def test_invalid_save_does_not_advance_to_next_isolate(self):
        accession = self.pending()
        first = accession.isolate_records.first()
        response = self.client.post(reverse('laboratory_revival_outcome', args=[first.pk]),
            {'status': 'revived', 'after_save': 'next'})
        self.assertEqual(response.url, reverse('laboratory_isolate_detail', args=[first.pk]))
        first.refresh_from_db()
        self.assertEqual(first.status, 'revival_pending')

    def test_save_preserves_history_and_processing_context(self):
        accession = self.pending()
        first = accession.isolate_records.first()
        response = self.client.post(reverse('laboratory_revival_outcome', args=[first.pk]),
            {**self.payload(), 'area': 'processing', 'history': '1'})
        self.assertIn('area=processing', response.url)
        self.assertIn('history=1', response.url)

    def test_filtered_worklist_uses_its_explicit_saved_url(self):
        target = reverse('laboratory_receiving_dashboard') + '?tab=action&stage=lyophilization&q=VSM'
        response = self.client.get(reverse('laboratory_receiving_workspace', args=[self.receipt.receiving_id]),
                                   {'next': target})
        self.assertContains(response, 'data-native-navigation class="btn btn-outline-primary"')
        self.assertEqual(response.context['return_to'], target)

    def test_queue_is_distinct_from_physical_batch_endorsement(self):
        accession = self.pending()
        first = accession.isolate_records.first()
        data = self.payload()
        record_revival_outcome(first.pk, data['status'], data['started_at'], data['completed_at'], '',
            self.lab_user, site_code=data['site_organism_code'], site_name=data['site_organism_name'])
        self.client.post(reverse('laboratory_queue_main_lab', args=[first.pk]))
        first.refresh_from_db()
        self.assertEqual(first.status, 'id_queued')
        self.assertIsNone(first.endorsed_at)
        self.assertIsNone(first.acknowledged_at)

    def test_worksheet_has_five_steps_without_an_inventory_form(self):
        accession = self.pending()
        response = self.client.get(reverse('laboratory_receiving_workspace', args=[self.receipt.receiving_id]))
        self.assertNotContains(response, 'id="organism-inventory"')
        self.assertNotContains(response, 'Save counts')
        self.assertContains(response, 'Step 3: Revival')
        self.assertContains(response, 'laboratory-form-position.js')
        self.assertContains(response, reverse('laboratory_isolate_detail', args=[accession.isolate_records.first().pk]))

    def test_main_lab_form_is_compact_and_keeps_instrument_and_final_fields(self):
        accession = self.pending()
        item = accession.isolate_records.first()
        item.status = 'id_testing'
        item.endorsed_at = item.acknowledged_at = timezone.now()
        item.save()
        self.lab_user.groups.add(Group.objects.get_or_create(name='Laboratory Staff')[0])
        response = self.client.get(reverse('main_lab_isolate_detail', args=[item.pk]))
        self.assertContains(response, 'mlid-entry-grid')
        self.assertNotContains(response, 'No criteria available')
        for field in ('final_organism_code', 'final_organism', 'organism_reported', 'instrument', 'cassette_reference'):
            self.assertContains(response, f'name="{field}"')
        self.assertContains(response, 'Different instrument organism (optional)')
        self.assertContains(response, 'laboratory-form-position.js')
        import os
        if os.environ.get('WORKFLOW_PREVIEW_PATH'):
            from pathlib import Path
            html = response.content.decode().replace('<head>', '<head><base href="http://127.0.0.1:8000/">', 1)
            html = html.replace('<main ', '<fieldset disabled style="border:0;margin:0;padding:0;"><main ', 1)
            html = html.replace('</main>', '</main></fieldset>', 1)
            Path(os.environ['WORKFLOW_PREVIEW_PATH']).write_text(html, encoding='utf-8')
