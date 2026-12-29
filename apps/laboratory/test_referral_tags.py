from datetime import date

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from apps.home.models import Antibiotic_List, Organism_List, ReferralCategory, Referral_Criteria, SiteData, Referred_Data
from apps.home_final.models import Final_AntibioticEntry, Final_Data
from apps.receiving.models import LaboratoryIsolate, LaboratoryReferralTag, ReceivingEvent
from apps.receiving import tests as receiving_fixtures
from .n439 import counts_by_site
from .referral_tags import matching_criteria


def summary_indicator(rows, label="FOR N439 - Tagged Isolates"):
    return next(row for row in rows if row["label"] == label)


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

    def test_n439_default_raw_column_updates_the_same_receiving_tag(self):
        receipt = self.isolate.accession_range.laboratory_receiving.receipt
        raw = Referred_Data.objects.create(AccessionNo=self.isolate.accession_number,
            SiteCode=receipt.site.SiteCode, Site_Org='kpn', Referral_Date=receipt.lab_date_received)
        self.client.force_login(self.lab_user)
        url = reverse('laboratory_referral_monitoring')
        response = self.client.get(url, {'year': 2026, 'tab': 'classify'})
        rows = response.context['automatic_rows']
        row = next(item for item in rows if item['id'] == raw.pk)
        pk = self.isolate.pk
        self.assertContains(response, f'name="n439_{pk}"', count=1)
        self.assertNotContains(response, f'name="raw_n439_{raw.pk}"')
        self.assertEqual(row['n439_id'], pk)
        self.assertEqual(len(response.context['unified_rows']), 1)
        before_events = ReceivingEvent.objects.count()
        data = {'auto_row': [raw.pk], f'auto_original_{raw.pk}': row['original'],
                'matrix_row': [pk], f'original_{pk}': '', f'original_n439_{pk}': '0', f'n439_{pk}': '1'}
        save_url = reverse('laboratory_referral_monitoring_matrix_save') + '?year=2026&stage=referral'
        self.assertEqual(self.client.post(save_url, data).status_code, 302)
        self.isolate.refresh_from_db()
        self.assertTrue(self.isolate.for_n439)
        self.assertEqual(ReceivingEvent.objects.count(), before_events + 1)
        summary = self.client.get(url, {'year': 2026})
        self.assertEqual(summary_indicator(summary.context['receiving_rows'])['total'], 1)
        # The unified row submits one receiving-side checkbox for both sources.
        data[f'original_n439_{pk}'] = '1'
        data.pop(f'n439_{pk}')
        self.assertEqual(self.client.post(save_url, data).status_code, 302)
        self.isolate.refresh_from_db()
        self.assertFalse(self.isolate.for_n439)
        self.assertEqual(ReceivingEvent.objects.count(), before_events + 2)

    def test_manual_effective_dates_filter_referral_date_and_saved_summary_tags(self):
        from .referral_monitoring import summary_data, filters
        from django.test import RequestFactory
        self.referral.effective_from = date(2026, 5, 1)
        self.referral.effective_to = date(2026, 5, 31)
        self.referral.save()
        accession = self.isolate.accession_range
        accession.date_referred = date(2026, 5, 1)
        accession.save(update_fields=['date_referred'])
        self.assertIn(self.referral, matching_criteria(self.isolate, 'referral'))
        raw = Referred_Data.objects.create(AccessionNo=self.isolate.accession_number,
            Referral_Date=date(2026, 5, 31))
        self.assertIn(self.referral, matching_criteria(self.isolate, 'referral'))
        LaboratoryReferralTag.objects.create(isolate=self.isolate, stage='referral', criterion=self.referral,
            organism_code='KPN', criterion_code='REF', report_label='Referral', tagged_by=self.lab_user)
        year = accession.laboratory_receiving.receipt.lab_date_received.year
        f = filters(RequestFactory().get('/', {'year': year, 'stage': 'referral'}))
        sites = [accession.laboratory_receiving.receipt.site.SiteCode]
        self.assertEqual(sum(summary_data(f, sites)[4]), 1)
        raw.Referral_Date = date(2026, 6, 1)
        raw.save()
        self.assertNotIn(self.referral, matching_criteria(self.isolate, 'referral'))
        self.assertEqual(sum(summary_data(f, sites)[4]), 0)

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

    def test_deleting_tagged_criterion_removes_only_its_tags(self):
        self.client.force_login(self.lab_user)
        self.assertEqual(self.post_tag("referral", self.referral).status_code, 302)
        self.assertTrue(LaboratoryReferralTag.objects.filter(isolate=self.isolate, criterion=self.referral).exists())
        self.client.force_login(self.main_user)
        self.assertEqual(self.post_tag("confirmatory", self.confirmed).status_code, 302)
        self.assertTrue(LaboratoryReferralTag.objects.filter(isolate=self.isolate, criterion=self.confirmed).exists())
        admin = User.objects.create_user("tag-delete-admin")
        admin.groups.add(Group.objects.get_or_create(name="Admin")[0])
        self.client.force_login(admin)
        response = self.client.post(reverse("delete_referral_setting", args=["criterion", self.referral.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Referral_Criteria.objects.filter(pk=self.referral.pk).exists())
        self.assertFalse(LaboratoryReferralTag.objects.filter(isolate=self.isolate, criterion=self.referral).exists())
        self.assertTrue(LaboratoryReferralTag.objects.filter(isolate=self.isolate, criterion=self.confirmed).exists())
        self.isolate.refresh_from_db()
        self.assertEqual(self.isolate.site_organism_code, "KPN")
        self.assertEqual(self.isolate.approved_organism_code, "ECO")
        self.assertNotIn(self.referral.pk, matching_criteria(self.isolate, "referral").values_list("pk", flat=True))

    def test_multiple_matches_keep_stage_organisms_independent(self):
        additional = Referral_Criteria.objects.create(
            organism=self.kpn, Ref_Crit_Code="REF2", report_label="Emerging",
        )
        self.client.force_login(self.lab_user)
        url = reverse("laboratory_referral_tag_save", args=[self.isolate.pk, "referral"])
        self.client.post(url, {"criterion": [self.referral.pk, additional.pk]})
        self.assertEqual(set(self.isolate.referral_tags.filter(stage="referral").values_list("criterion_id", flat=True)),
                         {self.referral.pk, additional.pk})
        self.client.force_login(self.main_user)
        self.post_tag("confirmatory", self.confirmed)
        self.assertEqual(set(self.isolate.referral_tags.filter(stage="referral").values_list("organism_code", flat=True)), {"KPN"})
        self.assertEqual(self.isolate.referral_tags.get(stage="confirmatory").organism_code, "ECO")
        self.client.force_login(self.lab_user)
        self.client.post(url, {"criterion": [self.referral.pk, self.confirmed.pk]})
        self.assertEqual(self.isolate.referral_tags.filter(stage="referral").count(), 2)
        self.client.post(url, {"criterion": [additional.pk]})
        self.assertEqual(self.isolate.referral_tags.get(stage="referral").criterion_id, additional.pk)
        self.assertEqual(self.isolate.referral_tags.filter(stage="confirmatory").count(), 1)

    def test_monitoring_filters_and_distinct_category_totals(self):
        additional = Referral_Criteria.objects.create(organism=self.kpn, Ref_Crit_Code="REF2", report_label="Extra")
        self.client.force_login(self.lab_user)
        self.client.post(reverse("laboratory_referral_tag_save", args=[self.isolate.pk, "referral"]),
                         {"criterion": [self.referral.pk, additional.pk]})
        self.client.force_login(self.main_user)
        self.post_tag("confirmatory", self.confirmed)
        url = reverse("laboratory_referral_monitoring")
        summary = self.client.get(url, {"year": 2026, "stage": "referral", "tab": "summary"})
        self.assertEqual(summary.status_code, 200)
        self.assertEqual(summary.context["unique_total"], 1)
        self.assertEqual(sum(category["total"] for category in summary.context["categories"]), 1)
        confirmed = self.client.get(url, {"year": 2026, "stage": "confirmatory", "tab": "classify", "organism": "ECO"})
        self.assertEqual(confirmed.context["page"].paginator.count, 1)
        site = self.client.get(url, {"year": 2026, "stage": "referral", "tab": "classify", "organism": "ECO"})
        self.assertEqual(site.context["page"].paginator.count, 0)
        export = self.client.get(url, {"year": 2026, "stage": "referral", "export": "csv"})
        self.assertContains(export, "Distinct isolates")
        self.assertContains(export, "KPN")
        self.assertNotContains(export, "Confirmed")
        self.assertEqual(self.client.post(reverse("laboratory_referral_monitoring_save", args=[self.isolate.pk]) +
                                         "?stage=referral&year=2026", {"criterion": []}).status_code, 403)

    def test_monthly_inventory_export(self):
        self.client.force_login(self.lab_user)
        url = reverse("laboratory_receiving_register_export", args=["csv"])
        response = self.client.get(url, {"year": 2026, "month": 11})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "TOTAL")
        self.assertContains(response, "Accession / Stock")
        response = self.client.get(reverse("laboratory_receiving_register_export", args=["xlsx"]),
                                   {"year": 2026, "month": 11})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b"PK"))

    def test_matrix_shows_checkbox_for_configured_stage_and_saves(self):
        second = Referral_Criteria.objects.create(
            organism=self.kpn, Ref_Crit_Code="REF2", report_label="Extra",
        )
        inactive = Referral_Criteria.objects.create(
            organism=self.kpn, Ref_Crit_Code="OFF", report_label="Inactive", is_active=False,
        )
        self.client.force_login(self.lab_user)
        url = reverse("laboratory_referral_monitoring")
        response = self.client.get(url, {"year": 2026, "tab": "classify", "stage": "referral"})
        self.assertEqual(response.status_code, 200)
        row = response.context["class_rows"][0]
        cells = {cell["id"]: cell for cell in row["cells"]}
        self.assertTrue(cells[self.referral.pk]["eligible"])
        self.assertTrue(cells[second.pk]["eligible"])
        self.assertFalse(cells[inactive.pk]["editable"])
        self.assertNotIn(self.confirmed.pk, cells)
        self.assertContains(response, 'class="matrix-checkbox"')
        self.assertContains(response, "Save All Changes")
        self.assertContains(response, "Total on this page")

        save_url = reverse("laboratory_referral_monitoring_matrix_save") + "?stage=referral&year=2026"
        pk = self.isolate.pk
        data = {"matrix_row": [pk], f"original_{pk}": "", f"criterion_{pk}": [self.referral.pk, second.pk]}
        self.assertEqual(self.client.post(save_url, data).status_code, 302)
        self.assertEqual(set(self.isolate.referral_tags.values_list("criterion_id", flat=True)),
                         {self.referral.pk, second.pk})
        # Invalid and stale requests must not remove the original tags.
        data[f"original_{pk}"] = f"{self.referral.pk},{second.pk}"
        data[f"criterion_{pk}"] = [inactive.pk]
        self.client.post(save_url, data)
        self.assertEqual(self.isolate.referral_tags.count(), 2)
        data[f"original_{pk}"] = ""
        data[f"criterion_{pk}"] = [self.referral.pk]
        self.client.post(save_url, data)
        self.assertEqual(self.isolate.referral_tags.count(), 2)
        self.client.force_login(self.main_user)
        self.assertEqual(self.client.post(save_url, data).status_code, 403)

    def test_matrix_legacy_codes_with_spaces_and_quiet_empty_state(self):
        self.referral.delete()
        legacy = Referral_Criteria.objects.create(
            Ref_Org_Code=" kPn ", Ref_Crit_Code="LEGACY", report_label="Legacy",
        )
        self.assertEqual(list(matching_criteria(self.isolate, "referral")), [legacy])
        self.client.force_login(self.lab_user)
        url = reverse("laboratory_referral_monitoring")
        response = self.client.get(url, {"year": 2026, "tab": "classify", "stage": "referral"})
        self.assertContains(response, "Legacy")
        self.assertContains(response, 'class="matrix-checkbox"')
        legacy.delete()
        response = self.client.get(url, {"year": 2026, "tab": "classify", "stage": "referral"})
        self.assertNotContains(response, 'alert alert-warning')
        self.assertContains(response, 'Tick or untick criteria, then save')
        self.assertEqual(response.context["matrix_categories"], [])
        self.assertEqual(response.context["matrix_status_messages"], ["No referral criteria configured for KPN."])
        self.assertNotContains(response, 'class="matrix-checkbox"')
        self.assertContains(response, 'class="matrix-n439-checkbox"')
        # Unavailable criteria stay disabled without a warning banner.
        self.confirmed.available_for_referral = True
        self.confirmed.save(update_fields=["available_for_referral"])
        response = self.client.get(url, {"year": 2026, "tab": "classify", "stage": "referral"})
        self.assertNotContains(response, "No active criteria enabled for this stage match the organisms on this page.")
        self.assertNotContains(response, 'alert alert-warning')
        self.assertFalse(response.context["matrix_categories"][0]["rows"][0]["cells"][0]["editable"])

    def test_n439_ast_calculations_retained_but_omitted_from_referral_summary(self):
        Antibiotic_List.objects.create(Whonet_Abx="CIP_NM", Abx_code="CIP", For_N439=True)
        Antibiotic_List.objects.create(Whonet_Abx="GEN_ND10", Abx_code="GEN", For_N439=True)
        Antibiotic_List.objects.create(Whonet_Abx="AMP_NM", Abx_code="AMP", For_N439=True)
        Antibiotic_List.objects.create(Whonet_Abx="MEM_NM", Abx_code="MEM", For_N439=False)
        Antibiotic_List.objects.create(Whonet_Abx="TCY_NM", Abx_code="TCY", For_N439=True)
        final = Final_Data.objects.create(
            f_AccessionNo=self.isolate.accession_number, f_SiteCode="RI",
            f_Referral_Date=date(2025, 12, 31),
        )

        def entry(isolate=final, **fields):
            return Final_AntibioticEntry.objects.create(ab_idNum_f_referred=isolate, **fields)

        # Two methods and duplicate rows for the same missing drug count once.
        entry(ab_Abx_code=" cip_nd5 ", ab_Disk_value=0)
        entry(ab_Abx_code="CIP_NM", ab_MIC_value=1)
        # A separate row/other method is a valid ARSRL retest.
        entry(ab_Abx_code="GEN_ND10", ab_Disk_value=15)
        entry(ab_Retest_Abx_code="GEN_NM", ab_Retest_MIC_enRIS="S")
        # RIS-only site result counts; a placeholder retest does not.
        entry(ab_Abx_code="AMP_NM", ab_MIC_enRIS="R", ab_Retest_Abx_code="AMP_NM",
              ab_Retest_MIC_enRIS="NT")
        entry(ab_Abx_code="MEM_NM", ab_MIC_value=2)  # not flagged
        # Retested drug must not satisfy a different antibiotic.
        entry(ab_Retest_Abx_code="MEM_NM", ab_Retest_MICValue=2)
        entry(ab_Retest_Abx_code="TCY_NM", ab_Retest_MICValue=2)  # ARSRL-only result

        # Legacy final records have no Laboratory Receiving accession.
        SiteData.objects.create(SiteCode="CRH", SiteName="Other Site")
        other = Final_Data.objects.create(f_AccessionNo="LEGACY-N439-01", f_SiteCode="CRH",
                                          f_Referral_Date=date(2026, 8, 1))
        entry(other, ab_Abx_code="GEN_ND10", ab_Disk_value=10)
        entry(other, ab_Abx_code="CIP_NM", ab_MIC_enRIS="NT")  # site not tested
        older = Final_Data.objects.create(f_AccessionNo="LEGACY-N439-02", f_SiteCode="RI",
                                          f_Referral_Date=date(2025, 8, 1))
        entry(older, ab_Abx_code="CIP_NM", ab_MIC_value=1)

        self.client.force_login(self.lab_user)
        url = reverse("laboratory_referral_monitoring")

        # The AST service stays available for a future report.
        site_counts, missing_counts = counts_by_site(2026)
        self.assertEqual(sum(site_counts.values()), 4)
        self.assertEqual(sum(missing_counts.values()), 3)
        self.assertEqual(site_counts["RI"], 3)
        self.assertEqual(missing_counts["RI"], 2)
        self.assertEqual(site_counts["CRH"], 1)
        self.assertEqual(missing_counts["CRH"], 1)
        self.assertEqual(counts_by_site(2026, "RI"), ({"RI": 3}, {"RI": 2}))
        self.assertEqual(counts_by_site(2025), ({"RI": 1}, {"RI": 1}))

        for stage in ("referral", "confirmatory"):
            response = self.client.get(url, {"year": 2026, "tab": "summary", "stage": stage})
            self.assertEqual(response.status_code, 200)
            rows = response.context["receiving_rows"]
            self.assertEqual([row["label"] for row in rows],
                             ["Overall Received", "Overall Rejected", "Overall Accepted",
                              "Total Raw Data Isolates", "FOR N439 - Tagged Isolates"])
            self.assertEqual(summary_indicator(rows)["total"], 0)
            self.assertNotContains(response, "N439 - Site Tested (AST)")
            self.assertNotContains(response, "N439 - ARSRL Not Tested (AST)")
        export = self.client.get(url, {"year": 2026, "site": "RI", "export": "csv"})
        self.assertContains(export, "N439,,FOR N439 - Tagged Isolates,,0,0")
        self.assertNotContains(export, "N439 - Site Tested (AST)")
        self.assertNotContains(export, "N439 - ARSRL Not Tested (AST)")
        from io import BytesIO
        from openpyxl import load_workbook
        xlsx = self.client.get(url, {"year": 2026, "site": "RI", "export": "xlsx"})
        self.assertEqual(xlsx.status_code, 200)
        workbook = load_workbook(BytesIO(xlsx.content), read_only=True)
        try:
            exported = list(workbook.active.values)
            self.assertIn(("N439", None, "FOR N439 - Tagged Isolates", None, 0, 0), exported)
            self.assertNotIn("N439 - Site Tested (AST)", [row[2] for row in exported])
            self.assertNotIn("N439 - ARSRL Not Tested (AST)", [row[2] for row in exported])
        finally:
            workbook.close()

        # New ARSRL results still change the retained AST service's missing count.
        entry(ab_Retest_Abx_code="CIP_NM", ab_Retest_MICValue=0)
        self.assertEqual(counts_by_site(2026, "RI"), ({"RI": 3}, {"RI": 1}))
        Antibiotic_List.objects.filter(Abx_code="AMP").update(For_N439=False)
        self.assertEqual(counts_by_site(2026, "RI"), ({"RI": 2}, {"RI": 0}))

    def test_manual_n439_is_independent_of_organism_criteria_and_automatic_count(self):
        self.referral.delete()
        self.client.force_login(self.lab_user)
        url = reverse("laboratory_referral_monitoring")
        pk = self.isolate.pk
        response = self.client.get(url, {"year": 2026, "tab": "classify", "stage": "referral"})
        self.assertContains(response, f'name="n439_{pk}"')
        self.assertContains(response, "Save All Changes")
        self.assertEqual(response.context["matrix_n439_total"], 0)
        save_url = reverse("laboratory_referral_monitoring_matrix_save") + "?stage=referral&year=2026"
        data = {"matrix_row": [pk], f"original_{pk}": "", f"original_n439_{pk}": "0",
                f"n439_{pk}": "1"}
        self.assertEqual(self.client.post(save_url, data).status_code, 302)
        self.isolate.refresh_from_db()
        self.assertTrue(self.isolate.for_n439)
        self.assertFalse(self.isolate.referral_tags.exists())
        self.assertTrue(ReceivingEvent.objects.filter(
            performed_by=self.lab_user, remarks__contains="FOR N439 tag").exists())

        summary = self.client.get(url, {"year": 2026, "tab": "summary", "site": "RI"})
        rows = summary.context["receiving_rows"]
        self.assertEqual(summary_indicator(rows)["label"], "FOR N439 - Tagged Isolates")
        self.assertEqual(summary_indicator(rows)["total"], 1)
        self.assertEqual(len(rows), 5)
        self.assertEqual(summary_indicator(self.client.get(url, {"year": 2025, "tab": "summary"}).context["receiving_rows"])["total"], 0)
        export = self.client.get(url, {"year": 2026, "site": "RI", "export": "csv"})
        self.assertContains(export, "N439,,FOR N439 - Tagged Isolates,,1,1")

        # Same isolate-level tag is visible in the confirmatory stage.
        self.client.force_login(self.main_user)
        response = self.client.get(url, {"year": 2026, "tab": "classify", "stage": "confirmatory"})
        self.assertEqual(response.context["matrix_n439_total"], 1)
        self.assertEqual(self.client.post(save_url, data).status_code, 403)
        self.client.force_login(self.lab_user)
        # Old forms leave the tag unchanged; current form can explicitly untick.
        self.client.post(save_url, {"matrix_row": [pk], f"original_{pk}": ""})
        self.isolate.refresh_from_db()
        self.assertTrue(self.isolate.for_n439)
        data[f"original_n439_{pk}"] = "1"
        del data[f"n439_{pk}"]
        self.assertEqual(self.client.post(save_url, data).status_code, 302)
        self.isolate.refresh_from_db()
        self.assertFalse(self.isolate.for_n439)
        self.assertEqual(summary_indicator(self.client.get(url, {"year": 2026, "tab": "summary"}).context["receiving_rows"])["total"], 0)
        # Stale baseline claiming it is already tagged cannot clear/rewrite the new state.
        audit_count = ReceivingEvent.objects.filter(remarks__contains="FOR N439 tag").count()
        self.client.post(save_url, data)
        self.assertEqual(ReceivingEvent.objects.filter(remarks__contains="FOR N439 tag").count(), audit_count)

    def test_summary_week_filter_links_and_export_use_the_same_cohort(self):
        receipt = self.isolate.accession_range.laboratory_receiving.receipt
        receipt.site = SiteData.objects.create(SiteCode="CRH", SiteName="Week one site")
        receipt.save(update_fields=["site"])
        self.isolate.for_n439 = True
        self.isolate.save(update_fields=["for_n439"])
        self.client.force_login(self.lab_user)
        self.post_tag("referral", self.referral)
        url = reverse("laboratory_referral_monitoring")
        response = self.client.get(url, {"year": 2026, "week": "Week 1", "tab": "summary"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["columns"], ["CRH", "ONP", "RTH", "ZPH", "ZMC"])
        self.assertEqual(response.context["unique_total"], 1)
        self.assertEqual(summary_indicator(response.context["receiving_rows"])["total"], 1)
        self.assertContains(response, 'class="sticky-total"')
        self.assertContains(response, 'aria-controls="ref-category-1"')
        for row in (summary_indicator(response.context["receiving_rows"]),
                    response.context["categories"][0],
                    response.context["categories"][0]["rows"][0],
                    response.context["unique_row"]):
            for link in (row["total_url"], row["display_cells"][0]["url"]):
                detail = self.client.get(url + link)
                self.assertEqual(detail.status_code, 200)
                self.assertEqual(detail.context["page"].paginator.count, 1)
        other = self.client.get(url, {"year": 2026, "week": "Week 2"})
        self.assertEqual(other.context["unique_total"], 0)
        self.assertEqual(summary_indicator(other.context["receiving_rows"])["total"], 0)
        self.assertEqual(other.context["receiving_rows"][0]["total"], 0)
        export = self.client.get(url, {"year": 2026, "week": "Week 1", "export": "csv"})
        import csv
        header = next(csv.reader(export.content.decode("utf-8-sig").splitlines()))
        self.assertEqual(header[-5:], ["CRH", "ONP", "RTH", "ZPH", "ZMC"])
        invalid = self.client.get(url, {"year": 2025, "week": "Week 1"})
        self.assertEqual(invalid.context["week"], "")
        self.assertEqual(invalid.context["week_options"], [])

    def test_historical_inventory_audit_reconciles_without_writes(self):
        from io import StringIO
        from django.core.management import call_command
        receipt = self.isolate.accession_range.laboratory_receiving.receipt
        receipt.site = SiteData.objects.create(SiteCode="CRH", SiteName="Audit site")
        receipt.save(update_fields=["site"])
        self.isolate.for_n439 = True
        self.isolate.save(update_fields=["for_n439"])
        year = receipt.lab_date_received.year
        Referred_Data.objects.create(AccessionNo=self.isolate.accession_number,
            SiteCode="CRH", Site_Org="kpn", Referral_Date=receipt.lab_date_received)
        Referred_Data.objects.create(AccessionNo="AUDIT-LEGACY",
            SiteCode="CRH", Referral_Date=date(year, 8, 1))
        Referred_Data.objects.create(AccessionNo="AUDIT-NO-SITE",
            Referral_Date=date(year, 8, 1))
        Referred_Data.objects.create(AccessionNo="AUDIT-UNDATED", SiteCode="CRH")
        before = list(Referred_Data.objects.order_by("pk").values())
        events = ReceivingEvent.objects.count()
        output = StringIO()
        call_command("audit_historical_inventory", year=year, stdout=output)
        lines = output.getvalue().splitlines()
        header = next(line for line in lines if line.startswith("site\t")).split("\t")
        totals = next(line for line in lines if line.startswith("TOTAL\t")).split("\t")
        counts = dict(zip(header[1:], map(int, totals[1:])))
        for key, expected in {"raw": 2, "raw_linked": 1, "raw_without_lab_link": 1,
                              "summary_raw": 2, "inventory_raw": 2, "n439": 1,
                              "summary_n439": 1, "site_id_blank": 1}.items():
            self.assertEqual(counts[key], expected, key)
        self.assertIn(f"Raw records excluded for blank site in {year}: 1", lines)
        self.assertIn("Raw records with no usable reporting date (all years): 1", lines)
        self.assertNotIn("AUDIT-LEGACY", output.getvalue())
        self.assertEqual(before, list(Referred_Data.objects.order_by("pk").values()))
        self.assertEqual(events, ReceivingEvent.objects.count())

    def test_raw_inventory_includes_legacy_and_linked_records_and_separate_exports(self):
        receipt = self.isolate.accession_range.laboratory_receiving.receipt
        receipt.site = SiteData.objects.create(SiteCode="CRH", SiteName="Week one site")
        receipt.save(update_fields=["site"])
        Referred_Data.objects.create(AccessionNo=self.isolate.accession_number,
            SiteCode="CRH", Site_Org="kpn", Referral_Date=receipt.lab_date_received)
        Referred_Data.objects.create(AccessionNo="LEGACY-INVENTORY-01",
            SiteCode="CRH", Site_Org="eco", Referral_Date=date(2026, 8, 1))
        Referred_Data.objects.create(AccessionNo="LEGACY-INVENTORY-02",
            SiteCode="CRH", Referral_Date=date(2025, 8, 1))
        self.client.force_login(self.lab_user)
        url = reverse("laboratory_referral_monitoring")
        query = {"year": 2026, "site": "CRH", "week": "Week 1"}
        for stage in ("referral", "confirmatory"):
            summary = self.client.get(url, {**query, "stage": stage, "tab": "summary"})
            self.assertEqual(summary.status_code, 200)
            self.assertEqual(summary_indicator(summary.context["receiving_rows"], "Total Raw Data Isolates")["total"], 2)
            self.assertFalse(any(cat.get("raw_inventory") for cat in summary.context["categories"]))
            self.assertContains(summary, "Total Raw Data Isolates", count=1)
            self.assertContains(summary, 'class="receiving-tab active" href="?tab=summary')
            self.assertNotContains(summary, 'class="receiving-tab active" href="?tab=inventory')
            inventory = self.client.get(url, {**query, "stage": stage, "tab": "inventory"})
            self.assertEqual(inventory.status_code, 200)
            self.assertEqual(len(inventory.context["receiving_rows"]), 1)
            self.assertContains(inventory, "Total Raw Data Isolates", count=1)
            self.assertContains(inventory, 'class="ref-summary-card raw-inventory-summary ref-inventory-inline-total"', count=1)
            self.assertNotContains(inventory, 'aria-label="Reporting totals"')
            self.assertNotContains(summary, 'class="ref-summary-card raw-inventory-summary ref-inventory-inline-total"')
            self.assertContains(inventory, 'class="receiving-tab active" href="?tab=inventory')
            self.assertNotContains(inventory, 'class="receiving-tab active" href="?tab=summary')
            self.assertContains(inventory, 'class="category-row"', count=1)
            category, = inventory.context["categories"]
            self.assertTrue(category["raw_inventory"])
            self.assertEqual(category["total"], 2)
            self.assertEqual(sum(row["total"] for row in category["rows"]), 2)
        export = self.client.get(url, {**query, "tab": "inventory", "export": "csv"})
        self.assertContains(export, "Raw Data,,Total Raw Data Isolates,,2,2")
        self.assertNotContains(export, "Overall Received")
        self.assertNotContains(export, "All classifications")
        export = self.client.get(url, {**query, "tab": "summary", "export": "csv"})
        self.assertContains(export, "Raw Data,,Total Raw Data Isolates,,2,2")
        self.assertNotContains(export, "Raw organism inventory")
        older = self.client.get(url, {"year": 2025, "site": "CRH", "tab": "inventory"})
        self.assertEqual(older.context["categories"][0]["total"], 1)

    def test_classification_cards_group_dynamic_categories_and_save_in_one_form(self):
        survey = ReferralCategory.objects.create(code="survey-test", label="Survey test")
        emerging = ReferralCategory.objects.create(code="emerging-test", label="Emerging test")
        self.referral.category = survey
        self.referral.save(update_fields=["category"])
        extra = Referral_Criteria.objects.create(
            organism=self.kpn, category=survey, Ref_Crit_Code="EXTRA-SURVEY", report_label="Extra survey",
        )
        emerging_criterion = Referral_Criteria.objects.create(
            organism=self.kpn, category=emerging, Ref_Crit_Code="EMERGING-TEST", report_label="Emerging",
        )
        # Even a newly configured category with no matching organism on the
        # current page should appear, with disabled checkboxes for this isolate.
        new_category = ReferralCategory.objects.create(code="new-test", label="New category")
        unmatched = Referral_Criteria.objects.create(
            organism=self.eco, category=new_category, Ref_Crit_Code="NEW-TEST", report_label="New criterion",
        )
        self.client.force_login(self.lab_user)
        url = reverse("laboratory_referral_monitoring")
        query = {"year": 2026, "tab": "classify", "stage": "referral"}
        summary = self.client.get(url, {"year": 2026, "stage": "referral"})
        summary_rows = {row["id"]: row for category in summary.context["categories"] for row in category["rows"]}
        for criterion in (extra, emerging_criterion, unmatched):
            self.assertIn(criterion.pk, summary_rows)
            self.assertEqual(summary_rows[criterion.pk]["total"], 0)
        response = self.client.get(url, query)
        self.assertEqual(response.status_code, 200)
        cards = {group["id"]: group for group in response.context["matrix_categories"]}
        self.assertEqual(set(cards), {"survey-test", "emerging-test", "new-test"})
        self.assertEqual({col["id"] for col in cards["survey-test"]["columns"]},
                         {self.referral.pk, extra.pk})
        self.assertEqual(len(cards["survey-test"]["rows"]), 1)
        self.assertFalse(cards["new-test"]["rows"][0]["cells"][0]["eligible"])
        self.assertFalse(cards["new-test"]["rows"][0]["cells"][0]["editable"])
        self.assertEqual(cards["new-test"]["columns"][0]["id"], unmatched.pk)
        pk = self.isolate.pk
        self.assertContains(response, 'name="matrix_row"', count=1)
        self.assertContains(response, f'name="original_{pk}"', count=1)
        self.assertContains(response, f'name="original_n439_{pk}"', count=1)
        self.assertContains(response, f'name="n439_{pk}"', count=1)
        self.assertContains(response, f'name="criterion_{pk}"', count=4)
        self.assertContains(response, 'title="Survey test ·')
        self.assertContains(response, 'title="New category ·')
        self.assertContains(response, "Save All Changes")

        save_url = reverse("laboratory_referral_monitoring_matrix_save") + "?stage=referral&year=2026"
        selected = [self.referral.pk, extra.pk, emerging_criterion.pk]
        data = {"matrix_row": [pk], f"original_{pk}": "",
                f"original_n439_{pk}": "0", f"n439_{pk}": "1", f"criterion_{pk}": selected}
        self.assertEqual(self.client.post(save_url, data).status_code, 302)
        self.isolate.refresh_from_db()
        self.assertTrue(self.isolate.for_n439)
        self.assertEqual(set(self.isolate.referral_tags.values_list("criterion_id", flat=True)), set(selected))
        summary = self.client.get(url, {"year": 2026, "stage": "referral"})
        summary_rows = {row["id"]: row for category in summary.context["categories"] for row in category["rows"]}
        self.assertEqual(summary_rows[extra.pk]["total"], 1)
        self.assertEqual(summary_rows[emerging_criterion.pk]["total"], 1)
        self.assertEqual(summary_rows[unmatched.pk]["total"], 0)
        response = self.client.get(url, query)
        cards = {group["id"]: group for group in response.context["matrix_categories"]}
        self.assertEqual(cards["survey-test"]["total"], 1)  # two criteria, one isolate
        self.assertEqual(cards["emerging-test"]["total"], 1)
        self.assertEqual(cards["new-test"]["total"], 0)
        self.assertEqual(response.context["matrix_n439_total"], 1)
        self.assertEqual(len(cards["survey-test"]["rows"][0]["saved_referral_tags"]), 2)
        # Retired saved criteria remain visible and removable.
        extra.is_active = False
        extra.save(update_fields=["is_active"])
        response = self.client.get(url, query)
        cards = {group["id"]: group for group in response.context["matrix_categories"]}
        cell = next(cell for cell in cards["survey-test"]["rows"][0]["cells"] if cell["id"] == extra.pk)
        self.assertTrue(cell["checked"])
        self.assertTrue(cell["editable"])
        self.assertFalse(cell["eligible"])
        # A matching organism's referral-only criterion stays disabled at confirmatory stage.
        unmatched.available_for_confirmatory = False
        unmatched.save(update_fields=["available_for_confirmatory"])
        self.client.force_login(self.main_user)
        response = self.client.get(url, {**query, "stage": "confirmatory"})
        cards = {group["id"]: group for group in response.context["matrix_categories"]}
        self.assertFalse(cards["new-test"]["rows"][0]["cells"][0]["eligible"])
        self.assertFalse(cards["new-test"]["rows"][0]["cells"][0]["editable"])

    def test_classification_drilldowns_keep_one_unified_matrix(self):
        def inspect(response, expected):
            self.assertContains(response, 'id="classification-matrix"', count=1)
            self.assertContains(response, 'form="classification-matrix"', count=expected)
            self.assertContains(response, 'data-matrix-isolate=', count=expected)
            if expected:
                self.assertContains(response, f'name="n439_{self.isolate.pk}"', count=1)
                self.assertContains(response, f'name="criterion_{self.isolate.pk}" value="{self.referral.pk}"')
                self.assertContains(response, 'title="Accordion test ·')
            else:
                self.assertNotContains(response, f'name="n439_{self.isolate.pk}"')

        category = ReferralCategory.objects.create(code="accordion-test", label="Accordion test")
        self.referral.category = category
        self.referral.save(update_fields=["category"])
        self.isolate.for_n439 = True
        self.isolate.save(update_fields=["for_n439"])
        self.client.force_login(self.lab_user)
        self.post_tag("referral", self.referral)
        url = reverse("laboratory_referral_monitoring")
        query = {"year": 2026, "tab": "classify", "stage": "referral"}
        for selection in ({}, {"category": category.code}, {"criterion": self.referral.pk},
                          {"tag_status": "n439"}, {"open_card": "category:" + category.code},
                          {"open_card": "category:missing"}):
            with self.subTest(selection=selection):
                inspect(self.client.get(url, {**query, **selection}), 1)
        inspect(self.client.get(url, {**query, "tag_status": "untagged"}), 0)
