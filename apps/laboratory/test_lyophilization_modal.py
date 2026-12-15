"""Regression coverage for Bench A's lyophilization modal and atomic submit."""
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth.models import User
from django.contrib.staticfiles import finders
from django.db import connection
from django.test import TestCase
from django.urls import reverse

from apps.laboratory.workflow import WorkflowError


class LyophilizationModalTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser("lyo-modal-admin", "lyo@example.test", "password")
        self.client.force_login(self.user)
        self.url = reverse("laboratory_proceed_lyophilization", args=[123])

    def test_worksheet_contains_isolate_specific_modal_with_required_dates(self):
        template = Path(__file__).parent.parent / "templates" / "laboratory" / "laboratory_workspace.html"
        html = template.read_text(encoding="utf-8")
        self.assertIn('data-target="#lyophilization-modal-{{ isolate.pk }}"', html)
        self.assertIn('id="lyophilization-modal-{{ isolate.pk }}"', html)
        self.assertIn('name="date_harvested"', html)
        self.assertIn('name="date_lyophilized"', html)
        self.assertIn('name="next" value="{{ worksheet_next_biobank }}"', html)
        self.assertIn('type="button" class="btn btn-outline-secondary" data-dismiss="modal"', html)

    @patch("apps.laboratory.identification_views.complete_lyophilization")
    @patch("apps.laboratory.identification_views.proceed_to_lyophilization")
    @patch("apps.laboratory.identification_views.get_object_or_404")
    def test_modal_submits_start_and_completion_in_one_transaction(self, lookup, proceed, complete):
        lookup.return_value = object()
        def validate_transaction(*args, **kwargs):
            self.assertTrue(connection.in_atomic_block)
        proceed.side_effect = validate_transaction
        complete.side_effect = validate_transaction
        response = self.client.post(self.url, {
            "date_harvested": "2026-12-01",
            "date_lyophilized": "2026-12-02",
        })
        self.assertEqual(response.status_code, 302)
        proceed.assert_called_once_with(123, self.user)
        complete.assert_called_once_with(123, "2026-12-01", "2026-12-02", self.user)

    @patch("apps.laboratory.identification_views.complete_lyophilization")
    @patch("apps.laboratory.identification_views.proceed_to_lyophilization")
    @patch("apps.laboratory.identification_views.get_object_or_404")
    def test_modal_invalid_dates_return_error_without_completion(self, lookup, proceed, complete):
        lookup.return_value = object()
        complete.side_effect = WorkflowError("Harvest date cannot be later than lyophilization date.")
        response = self.client.post(self.url, {
            "date_harvested": "2026-12-02",
            "date_lyophilized": "2026-12-01",
        })
        self.assertEqual(response.status_code, 302)
        proceed.assert_called_once()
        complete.assert_called_once()

    @patch("apps.laboratory.identification_views.complete_lyophilization")
    @patch("apps.laboratory.identification_views.proceed_to_lyophilization")
    @patch("apps.laboratory.identification_views.get_object_or_404")
    def test_legacy_proceed_does_not_automatically_complete(self, lookup, proceed, complete):
        lookup.return_value = object()
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 302)
        proceed.assert_called_once_with(123, self.user)
        complete.assert_not_called()
