"""Audit logging and Receiving timeline regression tests."""
from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.home.models import Batch_Table, Referred_Data
from apps.receiving.data_activity import batch_data_activity, record_data_activity
from apps.receiving.models import BatchCustody


class DataActivityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username="audit-review-admin", email="audit@example.test", password="unused"
        )
        self.batch = Batch_Table.objects.create(bat_Batch_Code="AUDIT-TEST")
        self.other_batch = Batch_Table.objects.create(bat_Batch_Code="AUDIT-OTHER")

    def test_actor_accession_timestamp_and_changed_fields_are_captured(self):
        record_data_activity(
            batch_id=self.batch.pk, user=self.user, action="raw_saved",
            accession="26ARS_001", fields=["Site_Org", "Antibiotic results"],
        )
        events = batch_data_activity(self.batch)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["actor"], self.user)
        self.assertEqual(events[0]["source"], "Raw Data")
        self.assertEqual(events[0]["label"], "Raw Data saved")
        self.assertIn("26ARS_001", events[0]["description"])
        self.assertIn("Antibiotic results", events[0]["description"])
        self.assertIsNotNone(events[0]["when"])

    def test_unrelated_admin_entries_and_other_batches_are_excluded(self):
        record_data_activity(batch_id=self.other_batch.pk, user=self.user, action="final_saved")
        LogEntry.objects.create(
            user=self.user, content_type=LogEntry.objects.first().content_type,
            object_id=str(self.batch.pk), object_repr="test", action_flag=2,
            change_message="A normal admin change",
        )
        self.assertEqual(batch_data_activity(self.batch), [])

    def test_recording_rejects_unknown_actions(self):
        with self.assertRaises(ValueError):
            record_data_activity(batch_id=self.batch.pk, user=self.user, action="bad")

    def test_prior_raw_after_final_edit_is_read_with_its_original_actor(self):
        from django.contrib.contenttypes.models import ContentType
        raw = Referred_Data.objects.create(
            Batch_id=self.batch, AccessionNo="AUDIT-RAW-001",
        )
        LogEntry.objects.create(
            user=self.user,
            content_type=ContentType.objects.get_for_model(Referred_Data),
            object_id=str(raw.pk), object_repr="Historical Raw edit",
            action_flag=2,
            change_message='{"action":"raw_edit_after_final_copy","changed_fields":["Site_Org"]}',
        )
        events = batch_data_activity(self.batch)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["label"], "Raw Data edited after Final copy")
        self.assertEqual(events[0]["actor"], self.user)
        self.assertIn("Site_Org", events[0]["description"])

    def test_receiving_tracking_page_includes_raw_final_and_release_actor(self):
        BatchCustody.objects.create(batch=self.batch, current_role="encoder")
        record_data_activity(batch_id=self.batch.pk, user=self.user, action="raw_saved", accession="A001")
        record_data_activity(batch_id=self.batch.pk, user=self.user, action="final_batch_copied", details="2 new")
        record_data_activity(batch_id=self.batch.pk, user=self.user, action="final_saved", accession="A001")
        record_data_activity(batch_id=self.batch.pk, user=self.user, action="released", details="Official release")
        self.client.force_login(self.user)
        response = self.client.get(reverse("receiving_workflow_detail", kwargs={"batch_id": self.batch.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Raw Data saved")
        self.assertContains(response, "Final Data edited")
        self.assertContains(response, "Raw Data copied to Final")
        self.assertContains(response, "Report released")
        self.assertContains(response, self.user.username)


class CourierReceiptActivityTests(TestCase):
    # Reuse the same actual Bench A intake fixture used by the receiving tests.
    from apps.receiving.tests import LaboratoryReceivingWorkspaceTests as _Fixture
    setUp = _Fixture.setUp
    create_pending_accession = _Fixture.create_pending_accession

    def test_courier_tracking_panel_shows_data_editor_and_release_actor(self):
        accession = self.create_pending_accession()
        batch = Batch_Table.objects.create(bat_Batch_Code="AUDIT-COURIER")
        accession.batch = batch
        accession.save(update_fields=["batch"])
        record_data_activity(
            batch_id=batch.pk, user=self.lab_user, action="raw_saved",
            accession="26ARS_RI0001", fields=["Site_Org"],
        )
        record_data_activity(
            batch_id=batch.pk, user=self.lab_user, action="final_saved",
            accession="26ARS_RI0001",
        )
        record_data_activity(
            batch_id=batch.pk, user=self.lab_user, action="released",
            details="Official release",
        )
        response = self.client.get(
            reverse("receiving_detail", kwargs={"receiving_id": self.receipt.receiving_id})
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Raw Data saved")
        self.assertContains(response, "Final Data edited")
        self.assertContains(response, "Report released")
        self.assertContains(response, self.lab_user.username)
