import json
from django.test import SimpleTestCase
from apps.home.recommendation_tables import (
    TABLE_MARKER, pdf_page_needs_compact, pdf_recommendation_row_count,
)


class RecommendationRowLayoutTests(SimpleTestCase):
    def test_three_rows_per_isolate_trigger_compact(self):
        self.assertTrue(pdf_page_needs_compact(["a\nb\nc", "d\ne\nf"]))

    def test_four_rows_in_either_isolate_remain_normal(self):
        for values in (["a\nb\nc\nd", ""], ["", "a\nb\nc\nd"]):
            self.assertFalse(pdf_page_needs_compact(values))

    def test_wrapped_text_counts_multiple_rows(self):
        self.assertEqual(pdf_recommendation_row_count("W" * 500), 4)
        self.assertFalse(pdf_page_needs_compact(["W" * 500]))
        self.assertTrue(pdf_page_needs_compact(["W" * 500, "W" * 500]))

    def test_wide_report_does_not_overcount_short_lines(self):
        line = "Please test and report the required antibiotics " * 4
        self.assertEqual(pdf_recommendation_row_count(line), 1)
        self.assertFalse(pdf_page_needs_compact(["\n".join([line] * 3)]))

    def test_table_header_counts_as_row(self):
        value = "Check results\n\n" + TABLE_MARKER + json.dumps([["Test"], ["A"], ["B"]])
        self.assertEqual(pdf_recommendation_row_count(value), 4)
        self.assertFalse(pdf_page_needs_compact([value]))
        self.assertTrue(pdf_page_needs_compact([value, value]))

    def test_three_table_rows_remain_normal(self):
        value = TABLE_MARKER + json.dumps([["Test"], ["A"], ["B"]])
        self.assertFalse(pdf_page_needs_compact([value]))

    def test_blank_recommendation(self):
        self.assertEqual(pdf_recommendation_row_count(""), 0)

    def test_combined_four_rows_normal_five_compact(self):
        for first in range(5):
            self.assertFalse(pdf_page_needs_compact(["\n".join(["a"] * first), "\n".join(["b"] * (4 - first))]))
        for first in range(6):
            self.assertTrue(pdf_page_needs_compact(["\n".join(["a"] * first), "\n".join(["b"] * (5 - first))]))
