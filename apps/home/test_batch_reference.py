"""Regression tests for manually entered four-digit batch reference ranges."""

from django.test import TestCase

from apps.home.forms import BatchTable_form


class BatchReferenceNumberTests(TestCase):
    def _form(self, batch_no, total_batch, submitted_reference="9999-9999"):
        return BatchTable_form(data={
            "bat_BatchNo": batch_no,
            "bat_Total_batch": total_batch,
            "bat_RefNo": submitted_reference,
        })

    def test_single_batch_has_four_digit_start_and_end(self):
        form = self._form("1", "1", "1")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["bat_RefNo"], "0001-0001")

    def test_reference_is_independent_of_batch_and_total(self):
        form = self._form("2", "15", "274-277")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["bat_RefNo"], "0274-0277")

    def test_leading_zero_inputs_are_normalized(self):
        form = self._form("0007", "0010", "0007-0010")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["bat_RefNo"], "0007-0010")

    def test_valid_submitted_reference_is_preserved(self):
        form = self._form("1", "2", "1234-9999")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["bat_RefNo"], "1234-9999")

    def test_limit_of_four_digits(self):
        form = self._form("9999", "9999")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["bat_RefNo"], "9999-9999")

    def test_rejects_reversed_range(self):
        form = self._form("3", "2")
        self.assertFalse(form.is_valid())

    def test_rejects_zero(self):
        form = self._form("0", "1")
        self.assertFalse(form.is_valid())

    def test_rejects_more_than_four_digits(self):
        form = self._form("1", "10000")
        self.assertFalse(form.is_valid())

    def test_requires_batch_number(self):
        form = self._form("", "2")
        self.assertFalse(form.is_valid())
        self.assertIn("bat_BatchNo", form.errors)

    def test_requires_total_batch(self):
        form = self._form("1", "")
        self.assertFalse(form.is_valid())
        self.assertIn("bat_Total_batch", form.errors)

    def test_rejects_non_integer_values(self):
        form = self._form("1.5", "2")
        self.assertFalse(form.is_valid())

    def test_requires_reference(self):
        form = self._form("1", "2", "")
        self.assertFalse(form.is_valid())
        self.assertIn("bat_RefNo", form.errors)

    def test_rejects_invalid_reference_ranges(self):
        for reference in ("3-2", "0", "10000", "abc", "1.5", "1-2-3"):
            with self.subTest(reference=reference):
                form = self._form("1", "2", reference)
                self.assertFalse(form.is_valid())
                self.assertIn("bat_RefNo", form.errors)

    def test_normalizes_reference_with_spaces(self):
        form = self._form("1", "2", "7 - 10")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["bat_RefNo"], "0007-0010")
