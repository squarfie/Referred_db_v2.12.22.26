from decimal import Decimal
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from apps.home.ris_form_inputs import (
    entry_values_match, preserve_omitted_inputs, save_without_breakpoint_refresh,
)


class RISFormInputTests(TestCase):
    def setUp(self):
        self.entry = SimpleNamespace(
            ab_Disk_value=21, ab_Disk_enRIS="S", ab_Disk_RIS="S",
            ab_MIC_value=Decimal("0.12"), ab_MIC_enRIS="S", ab_MIC_RIS="S",
            ab_MIC_operand="<=", ab_AlertMIC=True,
            ab_Retest_DiskValue=14, ab_Retest_Disk_enRIS="R",
            ab_Retest_MICValue=Decimal("0.50"), ab_Retest_MIC_enRIS="S",
            ab_Retest_MIC_operand=">", ab_Retest_AlertMIC=True,
            save=Mock(),
        )
        self.defaults = dict(
            ab_Disk_value=21, ab_Disk_enRIS="S", ab_MIC_value=0.12,
            ab_MIC_enRIS="S", ab_MIC_operand="<=", ab_AlertMIC=True,
        )

    def test_decimal_and_float_are_equivalent(self):
        self.assertTrue(entry_values_match(self.entry, self.defaults))

    def test_unchanged_row_does_not_save(self):
        self.assertTrue(save_without_breakpoint_refresh(
            self.entry, self.defaults, context_unchanged=True))
        self.entry.save.assert_not_called()

    def test_encoded_interpretation_only_does_not_refresh_breakpoints(self):
        defaults = dict(self.defaults, ab_Disk_enRIS="R")
        self.assertTrue(save_without_breakpoint_refresh(
            self.entry, defaults, context_unchanged=True))
        self.entry.save.assert_called_once_with(update_fields=["ab_Disk_enRIS"])
        self.assertEqual(self.entry.ab_Disk_RIS, "S")
        self.assertEqual(self.entry.ab_MIC_RIS, "S")

    def test_edited_calculation_inputs_require_refresh(self):
        for change in (dict(ab_Disk_value=20), dict(ab_MIC_value=0.25),
                       dict(ab_MIC_operand=">"), dict(ab_AlertMIC=False)):
            with self.subTest(change=change):
                self.assertFalse(save_without_breakpoint_refresh(
                    self.entry, dict(self.defaults, **change), context_unchanged=True))
        self.entry.save.assert_not_called()

    def test_changed_context_requires_refresh(self):
        self.assertFalse(save_without_breakpoint_refresh(
            self.entry, self.defaults, context_unchanged=False))
        self.entry.save.assert_not_called()

    def test_partial_disk_submission_preserves_mic(self):
        result = preserve_omitted_inputs(
            {"disk_CTX_ND30": "22"}, "CTX_ND30", self.entry,
            disk_value=22, mic_value=None, disk_enris="", mic_enris="",
            mic_operand="", alert_mic=False,
        )
        self.assertEqual(result, (22, Decimal("0.12"), "S", "S", "<=", True))

    def test_explicit_blank_is_not_restored(self):
        result = preserve_omitted_inputs(
            {"mic_CTX_ND30": "", "mic_enris_CTX_ND30": "", "mic_operand_CTX_ND30": ""},
            "CTX_ND30", self.entry, disk_value=None, mic_value=None,
            disk_enris="", mic_enris="", mic_operand="", alert_mic=False,
        )
        self.assertEqual(result, (21, None, "S", "", "", False))

    def test_retest_preserves_omitted_values_independently(self):
        result = preserve_omitted_inputs(
            {"retest_disk_enris_CTX_ND30": "S"}, "CTX_ND30", self.entry,
            retest=True, disk_value=None, mic_value=None, disk_enris="S",
            mic_enris="", mic_operand="", alert_mic=False,
        )
        self.assertEqual(result, (14, Decimal("0.50"), "S", "S", ">", True))

    def test_retest_metadata_only(self):
        defaults = dict(ab_Retest_DiskValue=14, ab_Retest_Disk_enRIS="S",
                        ab_Retest_MICValue=0.50, ab_Retest_MIC_enRIS="S",
                        ab_Retest_MIC_operand=">", ab_Retest_AlertMIC=True)
        self.assertTrue(save_without_breakpoint_refresh(
            self.entry, defaults, retest=True, context_unchanged=True))
        self.entry.save.assert_called_once_with(update_fields=["ab_Retest_Disk_enRIS"])

    def test_new_row_is_not_treated_as_existing(self):
        self.assertFalse(save_without_breakpoint_refresh(
            None, self.defaults, context_unchanged=True))
        self.assertEqual(preserve_omitted_inputs(
            {}, "CTX_ND30", None, disk_value=22, mic_value=None,
            disk_enris="S", mic_enris="", mic_operand="", alert_mic=False,
        ), (22, None, "S", "", "", False))
