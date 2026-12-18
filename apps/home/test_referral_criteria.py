from django.test import TestCase
from django.template.loader import render_to_string

from .forms import ref_criteriaForm
from .models import Antibiotic_List, Organism_List, Referral_Criteria, SpecimenTypeModel


class ReferralCriteriaTests(TestCase):
    def setUp(self):
        self.organism = Organism_List.objects.create(Whonet_Org_Code="test-ref", Organism="Test organism")
        self.specimen = SpecimenTypeModel.objects.create(Specimen_code="tst", Specimen_name="Test specimen")
        self.antibiotic = Antibiotic_List.objects.create(Whonet_Abx="TEST_NM", Antibiotic="Test drug")
        self.data = {
            "organism": self.organism.pk,
            "Ref_Crit_Code": "test",
            "report_label": "Carbapenem first isolates",
            "category": "structured",
            "match_type": "ast",
            "annual_quota": 10,
            "specimens": [self.specimen.pk],
            "antibiotics": [self.antibiotic.pk],
            "interpretation": "I_R",
            "antibiotic_match": "any",
            "age_unit": "years",
            "is_active": True,
        }

    def test_save_edit_and_disable_rule(self):
        form = ref_criteriaForm(self.data)
        self.assertTrue(form.is_valid(), form.errors)
        criterion = form.save()
        self.assertEqual(criterion.Ref_Org_Code, self.organism.Whonet_Org_Code)
        self.assertEqual(criterion.Ref_Crit_Code, "TEST")
        self.assertEqual(list(criterion.specimens.all()), [self.specimen])
        self.assertEqual(list(criterion.antibiotics.all()), [self.antibiotic])
        duplicate = ref_criteriaForm(self.data)
        self.assertFalse(duplicate.is_valid())
        self.assertIn("Ref_Crit_Code", duplicate.errors)
        edit = ref_criteriaForm({**self.data, "is_active": False}, instance=criterion)
        self.assertTrue(edit.is_valid(), edit.errors)
        edit.save()
        self.assertFalse(Referral_Criteria.objects.get(pk=criterion.pk).is_active)

    def test_invalid_ast_and_dates(self):
        form = ref_criteriaForm({
            **self.data, "antibiotics": [], "interpretation": "", "effective_from": "2026-08-01",
            "effective_to": "2026-07-01",
        })
        self.assertFalse(form.is_valid())
        self.assertIn("antibiotics", form.errors)
        self.assertIn("interpretation", form.errors)
        self.assertIn("effective_to", form.errors)

    def test_settings_tab_renders_catalog_and_age_unit(self):
        html = render_to_string("settings/tabs/ref_criteria_tab.html", {
            "ref_criteria_form": ref_criteriaForm(prefix="referral"),
        })
        self.assertIn("TEST-REF", html)
        self.assertIn('name="referral-age_unit"', html)
        self.assertIn("Save criterion", html)
