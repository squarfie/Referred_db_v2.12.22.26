from django.test import RequestFactory, SimpleTestCase
from apps.home.ris_validation import validate_ris_post, RIS_PREFIXES


class RISValidationTests(SimpleTestCase):
    def test_valid_values_normalized(self):
        for prefix in RIS_PREFIXES:
            for value in ("r", " I ", "s", "ns", "sdd", ""):
                with self.subTest(prefix=prefix, value=value):
                    key = prefix + "AMK"
                    request = RequestFactory().post("/", {key: value})
                    self.assertIsNone(validate_ris_post(request))
                    self.assertEqual(request.POST[key], value.strip().upper())

    def test_invalid_values_rejected(self):
        for prefix in RIS_PREFIXES:
            for value in ("O", "0", "X", "RS", "SI"):
                with self.subTest(prefix=prefix, value=value):
                    request = RequestFactory().post("/", {prefix + "AMK": value})
                    self.assertEqual(validate_ris_post(request).status_code, 400)

    def test_duplicate_invalid_value_rejected(self):
        request = RequestFactory().post("/", {"mic_enris_AMK": ["O", "S"]})
        self.assertEqual(validate_ris_post(request).status_code, 400)
