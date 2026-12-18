from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from apps.home.models import Organism_List, Referral_Criteria
from apps.receiving.models import LaboratoryIsolate, LaboratoryReferralTag, ReceivingEvent
from apps.receiving import tests as receiving_fixtures
from .referral_tags import matching_criteria


class ReferralTagTests(TestCase):
    create_pending_accession = receiving_fixtures.LaboratoryReceivingWorkspaceTests.create_pending_accession

    def setUp(self):
        receiving_fixtures.LaboratoryReceivingWorkspaceTests.setUp(self)
        self.main_user = User.objects.create_user("referral-main-lab")
        self.main_user.groups.add(Group.objects.get_or_create(name="Laboratory Staff")[0])
        accession = self.create_pending_accession()
        self.isolate = LaboratoryIsolate.objects.create(
            accession_range=accession, accession_number=accession.accession_numbers[0],
            site_organism_code="KPN", approved_organism_code="ECO",
            identification_source="main_lab", status="id_complete",
        )
        self.kpn, _ = Organism_List.objects.get_or_create(Whonet_Org_Code="kpn", defaults={"Organism": "Klebsiella pneumoniae"})
        self.eco, _ = Organism_List.objects.get_or_create(Whonet_Org_Code="eco", defaults={"Organism": "Escherichia coli"})
        self.referral = Referral_Criteria.objects.create(
            organism=self.kpn, Ref_Crit_Code="REF", report_label="Referral", available_for_confirmatory=False,
        )
        self.confirmed = Referral_Criteria.objects.create(
            organism=self.eco, Ref_Crit_Code="CONF", report_label="Confirmed", available_for_referral=False,
        )

    def post_tag(self, stage, criterion):
        return self.client.post(reverse("laboratory_referral_tag_save", args=[self.isolate.pk, stage]), {
            "criterion": criterion.pk if criterion else "",
        })

    def test_independent_tags_and_permissions(self):
        self.client.force_login(self.lab_user)
        self.assertEqual(self.post_tag("referral", self.referral).status_code, 302)
        self.assertEqual(self.post_tag("confirmatory", self.confirmed).status_code, 403)
        self.client.force_login(self.main_user)
        self.assertEqual(self.post_tag("confirmatory", self.confirmed).status_code, 302)
        self.assertEqual(self.post_tag("referral", None).status_code, 403)
        self.assertEqual(self.isolate.referral_tags.count(), 2)
        self.assertEqual(self.isolate.referral_tags.get(stage="referral").criterion, self.referral)
        self.assertEqual(self.isolate.referral_tags.get(stage="confirmatory").criterion, self.confirmed)
        self.assertTrue(ReceivingEvent.objects.filter(remarks__contains="Confirmatory (Main Lab) tag").exists())
        self.post_tag("confirmatory", None)
        self.assertEqual(self.isolate.referral_tags.count(), 1)

    def test_organism_and_stage_restrictions(self):
        self.assertEqual(list(matching_criteria(self.isolate, "referral")), [self.referral])
        self.assertEqual(list(matching_criteria(self.isolate, "confirmatory")), [self.confirmed])
        self.client.force_login(self.lab_user)
        self.post_tag("referral", self.confirmed)
        self.assertFalse(LaboratoryReferralTag.objects.filter(isolate=self.isolate).exists())
        self.referral.is_active = False
        self.referral.save()
        self.post_tag("referral", self.referral)
        self.assertFalse(LaboratoryReferralTag.objects.filter(isolate=self.isolate).exists())

    def test_tagged_criterion_cannot_be_deleted(self):
        self.client.force_login(self.lab_user)
        self.post_tag("referral", self.referral)
        admin = User.objects.create_user("tag-delete-admin")
        admin.groups.add(Group.objects.get_or_create(name="Admin")[0])
        self.client.force_login(admin)
        response = self.client.post(reverse("delete_referral_setting", args=["criterion", self.referral.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Referral_Criteria.objects.filter(pk=self.referral.pk).exists())
        self.assertTrue(LaboratoryReferralTag.objects.filter(isolate=self.isolate, criterion=self.referral).exists())
