"""Complete chronological batch tracking history regression tests."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.home.models import Batch_Table
from apps.receiving.activity import batch_full_activity
from apps.receiving.data_activity import record_data_activity
from apps.receiving.models import BatchCustody, BatchCustodyEvent


class FullBatchHistoryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser("history-admin", "history@example.test", "password")
        self.batch = Batch_Table.objects.create(
            bat_Batch_Code="TRACK-001", created_by=self.user,
        )
        self.other = Batch_Table.objects.create(bat_Batch_Code="TRACK-OTHER")
        self.custody = BatchCustody.objects.create(batch=self.batch, current_role="DMU Encoder")
        self.client.force_login(self.user)

    def test_oldest_first_uses_actual_event_times_not_creation_order(self):
        earlier = timezone.now() - timedelta(days=3)
        later = timezone.now() - timedelta(days=1)
        BatchCustodyEvent.objects.create(
            custody=self.custody, action="endorsed",
            from_role="DMU Encoder", to_role="Checker",
            performed_at=later, performed_by=self.user,
        )
        BatchCustodyEvent.objects.create(
            custody=self.custody, action="initialized",
            from_role="DMU Encoder", performed_at=earlier,
            performed_by=self.user,
        )
        activity = batch_full_activity(self.batch)
        custody_events = [event for event in activity if event["source"] == "Custody"]
        self.assertEqual([event["label"] for event in custody_events],
                         ["Custody Initialized", "Endorsed"])
        self.assertEqual([event["when"] for event in custody_events], [earlier, later])

    def test_full_history_shows_data_changes_and_filters_without_editing_records(self):
        record_data_activity(
            batch_id=self.batch.pk, user=self.user,
            action="raw_saved", accession="TRACK-001-A",
        )
        record_data_activity(
            batch_id=self.batch.pk, user=self.user,
            action="final_saved", accession="TRACK-001-A",
        )
        record_data_activity(
            batch_id=self.other.pk, user=self.user,
            action="released", details="Unrelated batch",
        )
        url = reverse("receiving_workflow_detail", args=[self.batch.pk])
        full = self.client.get(url)
        self.assertEqual(full.status_code, 200)
        self.assertContains(full, "Full activity and tracking history")
        self.assertContains(full, "Raw Data saved")
        self.assertContains(full, "Final Data edited")
        self.assertNotContains(full, "Unrelated batch")
        self.assertContains(full, self.user.username)
        self.assertContains(full, "Filter tracking history by process")

        filtered = self.client.get(url, {"source": "Raw Data"})
        self.assertContains(filtered, "Raw Data saved")
        self.assertNotContains(filtered, "Final Data edited")
        self.assertGreaterEqual(filtered.context["total_events"], 3)
        self.assertEqual(
            [event["label"] for event in filtered.context["activity"]],
            ["Raw Data batch created", "Raw Data saved"],
        )
        self.assertTrue(all(
            event["source"] == "Raw Data"
            for event in filtered.context["activity"]
        ))

    def test_authenticated_user_without_custody_role_can_view_full_history(self):
        ordinary_user = User.objects.create_user(
            "ordinary-history-reader", password="password"
        )
        record_data_activity(
            batch_id=self.batch.pk, user=self.user, action="raw_saved",
            accession="TRACK-001-A",
        )
        self.client.force_login(ordinary_user)
        response = self.client.get(
            reverse("receiving_workflow_detail", args=[self.batch.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Raw Data saved")
        self.assertContains(response, self.user.username)

    def test_anonymous_users_cannot_view_tracking_history(self):
        self.client.logout()
        response = self.client.get(
            reverse("receiving_workflow_detail", args=[self.batch.pk])
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response.url)

    def test_unknown_filter_falls_back_to_full_history(self):
        record_data_activity(batch_id=self.batch.pk, user=self.user, action="raw_saved")
        response = self.client.get(
            reverse("receiving_workflow_detail", args=[self.batch.pk]),
            {"source": "unknown"},
        )
        self.assertEqual(response.context["selected_source"], "all")
        self.assertTrue(any(e["label"] == "Raw Data saved" for e in response.context["activity"]))


class LaboratoryBatchHistoryTests(TestCase):
    from apps.receiving.tests import LaboratoryReceivingWorkspaceTests as Fixture
    setUp = Fixture.setUp
    create_pending_accession = Fixture.create_pending_accession

    def test_excel_export_filters_by_receipt_date_and_keeps_workbook_text_safe(self):
        from io import BytesIO
        from openpyxl import load_workbook

        accession = self.create_pending_accession()
        batch = Batch_Table.objects.create(bat_Batch_Code="EXPORT-001")
        accession.batch = batch
        accession.save(update_fields=["batch"])
        BatchCustody.objects.create(batch=batch, current_role="DMU Encoder")
        record_data_activity(
            batch_id=batch.pk, user=self.lab_user, action="raw_saved",
            details="=1+1",
        )
        self.client.force_login(self.lab_user)
        url = reverse("receiving_tracking_history_index")
        received = self.receipt.date_received
        response = self.client.get(url, {
            "received_from": received.isoformat(), "received_to": received.isoformat(),
            "download": "xlsx",
        })
        self.assertEqual(response.status_code, 200)
        sheet = load_workbook(BytesIO(response.content), read_only=True).active
        rows = list(sheet.iter_rows(min_row=2))
        self.assertTrue(rows)
        self.assertTrue(all(row[0].value.date() == received for row in rows))
        self.assertTrue(all(row[5].value == "EXPORT-001" for row in rows))
        details = next(row[7] for row in rows if row[7].value == "=1+1")
        self.assertEqual(details.data_type, "s")

        later = (received + timedelta(days=1)).isoformat()
        excluded = self.client.get(url, {
            "received_from": later, "received_to": later, "download": "xlsx",
        })
        empty_sheet = load_workbook(BytesIO(excluded.content), read_only=True).active
        self.assertEqual(empty_sheet.max_row, 1)

    def test_only_linked_range_milestones_appear_for_its_generated_batch(self):
        accession = self.create_pending_accession()
        batch = Batch_Table.objects.create(
            bat_Batch_Code="LAB-TRACK-001", created_by=self.lab_user,
        )
        accession.batch = batch
        accession.save(update_fields=["batch"])
        activity = batch_full_activity(batch)
        self.assertTrue(any(event["label"] == "Accession range assigned" for event in activity))
        self.assertTrue(any(event["source"] == "Receiving" for event in activity)
                        if self.receipt.events.exists() else
                        any(event["source"] == "Bench A" for event in activity))
        self.assertEqual(activity, sorted(
            activity, key=lambda e: (e["when"], e["source"], e["label"], e["description"])
        ))
