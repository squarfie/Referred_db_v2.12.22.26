from django.test import TestCase
from django.template.loader import render_to_string
from django.contrib.auth.models import Group, User
from django.urls import reverse

from .forms import ReferralCategoryForm, ReferralMatchTypeForm, ref_criteriaForm
from .models import Antibiotic_List, Organism_List, ReferralCategory, ReferralMatchType, Referral_Criteria, SpecimenTypeModel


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
            "available_for_referral": True,
            "available_for_confirmatory": True,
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

    def test_custom_options_and_disabled_saved_selection(self):
        category_form = ReferralCategoryForm({"code": "survey-custom", "label": "Custom survey", "is_active": True})
        self.assertTrue(category_form.is_valid(), category_form.errors)
        category = category_form.save()
        match_type = ReferralMatchType.objects.create(
            code="custom-ast", label="Carbapenem resistance", behavior="ast"
        )
        data = {**self.data, "category": category.code, "match_type": match_type.code}
        invalid = ref_criteriaForm({**data, "antibiotics": []})
        self.assertFalse(invalid.is_valid())
        self.assertIn("antibiotics", invalid.errors)
        form = ref_criteriaForm(data)
        self.assertTrue(form.is_valid(), form.errors)
        criterion = form.save()
        edit = ReferralMatchTypeForm({"code": "changed-code", "label": "Renamed", "behavior": "manual"}, instance=match_type)
        self.assertTrue(edit.is_valid(), edit.errors)
        edit.save()
        criterion.refresh_from_db()
        self.assertEqual(criterion.get_match_type_display(), "Renamed")
        self.assertEqual(criterion.match_type.behavior, "ast")
        self.assertFalse(criterion.match_type.is_active)
        self.assertEqual(criterion.match_type_id, "custom-ast")
        existing = ref_criteriaForm(data, instance=criterion)
        self.assertTrue(existing.is_valid(), existing.errors)
        new = ref_criteriaForm({**data, "Ref_Crit_Code": "OTHER"})
        self.assertFalse(new.is_valid())
        self.assertIn("match_type", new.errors)

    def test_settings_tab_renders_catalog_and_age_unit(self):
        html = render_to_string("settings/tabs/ref_criteria_tab.html", {
            "ref_criteria_form": ref_criteriaForm(prefix="referral"),
        })
        self.assertIn("TEST-REF", html)
        self.assertIn('name="referral-age_unit"', html)
        self.assertIn("Save criterion", html)

    def test_dropdown_items_can_be_saved_from_settings(self):
        admin = User.objects.create_user("referral-settings-admin")
        admin.groups.add(Group.objects.get_or_create(name="Admin")[0])
        self.client.force_login(admin)
        settings_url = reverse("settings_page") + "?tab=ref_criteria"
        response = self.client.post(settings_url + "&referral_options=category", {
            "category-option-code": "special-project", "category-option-label": "Special project",
            "category-option-requires_project": "on", "category-option-is_active": "on",
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(ReferralCategory.objects.get(code="special-project").requires_project)
        response = self.client.post(settings_url + "&referral_options=match_type", {
            "match-option-code": "custom-pan", "match-option-label": "Custom pan susceptible",
            "match-option-is_active": "on",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(ReferralMatchType.objects.get(code="custom-pan").behavior, "manual")
        self.assertNotIn("behavior", ReferralMatchTypeForm().fields)
        self.assertEqual(ReferralMatchTypeForm().fields["label"].label, "Match type")

    def test_delete_unused_referral_settings_and_protect_used_options(self):
        admin = User.objects.create_user("referral-delete-admin")
        admin.groups.add(Group.objects.get_or_create(name="Admin")[0])
        self.client.force_login(admin)
        category = ReferralCategory.objects.create(code="delete-cat", label="Delete category")
        match_type = ReferralMatchType.objects.create(code="delete-type", label="Delete match type", behavior="ast")
        form = ref_criteriaForm({**self.data, "category": category.code, "match_type": match_type.code})
        self.assertTrue(form.is_valid(), form.errors)
        criterion = form.save()
        for kind, item in (("category", category), ("match_type", match_type)):
            url = reverse("delete_referral_setting", args=[kind, item.pk])
            self.assertEqual(self.client.post(url).status_code, 302)
            self.assertTrue(type(item).objects.filter(pk=item.pk).exists())
        criterion_url = reverse("delete_referral_setting", args=["criterion", criterion.pk])
        self.assertEqual(self.client.get(criterion_url).status_code, 405)
        self.client.post(criterion_url)
        self.assertFalse(Referral_Criteria.objects.filter(pk=criterion.pk).exists())
        for kind, item in (("category", category), ("match_type", match_type)):
            self.client.post(reverse("delete_referral_setting", args=[kind, item.pk]))
            self.assertFalse(type(item).objects.filter(pk=item.pk).exists())
        default = ReferralMatchType.objects.get(code="manual")
        self.client.post(reverse("delete_referral_setting", args=["match_type", default.pk]))
        self.assertTrue(ReferralMatchType.objects.filter(pk=default.pk).exists())
