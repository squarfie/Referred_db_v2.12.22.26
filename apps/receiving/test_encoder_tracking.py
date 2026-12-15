"""Regression tests for original encoder attribution and shared history access."""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.home.models import Batch_Table, Referred_Data
from apps.receiving.data_activity import (
    batch_data_activity, record_data_activity, record_raw_encoding,
    record_raw_import,
)
from apps.receiving.models import BatchCustody


class OriginalEncoderAttributionTests(TestCase):
    def setUp(self):
        self.first_user = User.objects.create_user("first-encoder", password="password")
        self.editor = User.objects.create_user("later-editor", password="password")
        self.batch = Batch_Table.objects.create(bat_Batch_Code="ENCODER-AUDIT-001")
        self.raw = Referred_Data.objects.create(
            Batch_id=self.batch, AccessionNo="ENCODER-001",
        )

    def test_first_encoder_preserved_when_different_user_edits(self):
        record_raw_encoding(
            isolate=self.raw, user=self.first_user,
            changed_fields=["Patient_ID"], previously_encoded=False,
        )
        record_raw_encoding(
            isolate=self.raw, user=self.editor,
            changed_fields=["Spec_Date"], previously_encoded=True,
        )
        events = [
            e for e in batch_data_activity(self.batch) if e["source"] == "Raw Data"
        ]
        self.assertEqual([e["label"] for e in events], [
            "Raw Data initially encoded", "Raw Data edited",
        ])
        self.assertEqual([e["actor"] for e in events], [
            self.first_user, self.editor,
        ])
        self.assertTrue(events[0]["when"] <= events[1]["when"])

    def test_repeat_empty_previous_state_never_replaces_first_encoder(self):
        record_raw_encoding(
            isolate=self.raw, user=self.first_user,
            changed_fields=["Patient_ID"], previously_encoded=False,
        )
        record_raw_encoding(
            isolate=self.raw, user=self.editor,
            changed_fields=["Site_Org"], previously_encoded=False,
        )
        events = [
            e for e in batch_data_activity(self.batch) if e["source"] == "Raw Data"
        ]
        self.assertEqual(events[0]["label"], "Raw Data initially encoded")
        self.assertEqual(events[1]["label"], "Raw Data edited")

    def test_legacy_populated_raw_record_is_not_falsely_claimed_as_new(self):
        record_raw_encoding(
            isolate=self.raw, user=self.editor,
            changed_fields=["Site_Org"], previously_encoded=True,
        )
        events = batch_data_activity(self.batch)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["label"], "Raw Data edited")

    def test_initial_import_remains_attributed_after_batch_assignment(self):
        self.raw.Batch_id = None
        self.raw.save(update_fields=["Batch_id"])
        record_raw_import(
            isolate=self.raw, user=self.first_user, created=True,
            fields=["Patient_ID"],
        )
        self.raw.Batch_id = self.batch
        self.raw.save(update_fields=["Batch_id"])
        events = batch_data_activity(self.batch)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["label"], "Raw Data initially imported")
        self.assertEqual(events[0]["actor"], self.first_user)

    def test_final_first_copy_does_not_get_renamed_as_final_edit(self):
        record_data_activity(
            batch_id=self.batch.pk, user=self.first_user,
            action="final_initial_copied", accession=self.raw.AccessionNo,
        )
        record_data_activity(
            batch_id=self.batch.pk, user=self.editor,
            action="final_saved", accession=self.raw.AccessionNo,
        )
        events = [
            e for e in batch_data_activity(self.batch)
            if e["source"] == "Final Data"
        ]
        self.assertEqual([e["label"] for e in events], [
            "Final Data initially copied", "Final Data edited",
        ])
        self.assertEqual(events[0]["actor"], self.first_user)


class SharedTrackingDirectoryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("non-custody-reader", password="password")
        self.batch = Batch_Table.objects.create(bat_Batch_Code="HISTORY-12345")
        self.other = Batch_Table.objects.create(bat_Batch_Code="DIFFERENT-999")
        BatchCustody.objects.create(batch=self.batch, current_role="DMU Encoder")
        BatchCustody.objects.create(batch=self.other, current_role="LAB Encoder")

    def test_any_authenticated_user_can_search_and_open_history(self):
        self.client.force_login(self.user)
        index = self.client.get(reverse("receiving_tracking_history_index"), {"q": "HISTORY-12345"})
        self.assertEqual(index.status_code, 200)
        self.assertContains(index, "HISTORY-12345")
        self.assertNotContains(index, "DIFFERENT-999")
        self.assertContains(index, "View Full History")
        detail = self.client.get(reverse("receiving_workflow_detail", args=[self.batch.pk]))
        self.assertEqual(detail.status_code, 200)
        self.assertNotContains(detail, "Submit endorsement")

    def test_anonymous_history_directory_redirects_to_login(self):
        result = self.client.get(reverse("receiving_tracking_history_index"))
        self.assertEqual(result.status_code, 302)
        self.assertIn("login", result.url)

    def test_directory_shows_all_batches_not_just_actionable_custody(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("receiving_tracking_history_index"))
        self.assertContains(response, "HISTORY-12345")
        self.assertContains(response, "DIFFERENT-999")
        self.assertEqual(response.context["page_obj"].paginator.count, 2)
