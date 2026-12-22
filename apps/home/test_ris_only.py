"""RIS-only encoding must survive saving and reach laboratory reports."""
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory, TestCase
from django.template.loader import get_template, render_to_string

from apps.home import views as raw_views
from apps.home.models import AntibioticEntry, Antibiotic_List, AntibioticPrintPanel, Batch_Table, Referred_Data
from apps.home_final import views as final_views
from apps.home_final.models import Final_AntibioticEntry, Final_Data


class RisOnlyTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = User.objects.create_user("ris-checker")
        self.user.groups.add(Group.objects.get_or_create(name="Checker")[0])
        self.batch = Batch_Table.objects.create(bat_Batch_Code="RIS", created_by=self.user)
        self.raw = Referred_Data.objects.create(
            AccessionNo="RIS-RAW", Batch_id=self.batch, Site_Org="eco", ars_OrgCode="eco",
        )
        self.final = Final_Data.objects.create(
            f_AccessionNo="RIS-FINAL", f_Site_Org="eco", f_ars_OrgCode="eco",
        )
        self.antibiotics = [
            Antibiotic_List.objects.create(
                Whonet_Abx="AMC_ND20", Abx_code="AMC", Antibiotic="Amoxicillin/clavulanic acid",
                Disk_Abx=True,
            ),
            Antibiotic_List.objects.create(
                Whonet_Abx="AMK_NM", Abx_code="AMK", Antibiotic="Amikacin", Disk_Abx=False,
            ),
        ]

    def request(self, data=None):
        request = self.factory.post("/", data or {})
        request.user = self.user
        request.session = {}
        request._messages = FallbackStorage(request)
        return request

    def test_encoding_saves_ris_without_values(self):
        cases = (
            (raw_views, "raw_data", self.raw, AntibioticEntry, "ab_idNum_referred", "Referred_Form", "_raw_antibiotics_for_panel"),
            (raw_views, "edit_data", self.raw, AntibioticEntry, "ab_idNum_referred", "Referred_Form", "_raw_antibiotics_for_panel"),
            (final_views, "edit_final_data", self.final, Final_AntibioticEntry, "ab_idNum_f_referred", "FinalReferred_Form", "_final_antibiotics_for_panel"),
        )
        data = {
            "disk_enris_AMC_ND20": "r", "mic_enris_AMK_NM": "s",
            "retest_disk_enris_AMC_ND20": "i", "retest_mic_enris_AMK_NM": "r",
        }
        for module, view, isolate, model, fk, form_name, panel_name in cases:
            with self.subTest(view=view):
                model.objects.all().delete()
                # Keep demographic validation separate; exercise real antibiotic persistence.
                with patch.object(module, form_name) as form, patch.object(
                    module, panel_name, return_value=self.antibiotics,
                ):
                    form.return_value.is_valid.return_value = True
                    form.return_value.save.return_value = isolate
                    form.return_value.changed_data = []
                    response = getattr(module, view)(self.request(data), isolate.pk)
                self.assertEqual(response.status_code, 302)
                for code, main_field, retest_field, expected in (
                    ("AMC_ND20", "ab_Disk_enRIS", "ab_Retest_Disk_enRIS", ("R", "I")),
                    ("AMK_NM", "ab_MIC_enRIS", "ab_Retest_MIC_enRIS", ("S", "R")),
                ):
                    self.assertTrue(model.objects.filter(**{fk: isolate, "ab_Abx_code": code}).exists())
                    main = model.objects.get(**{fk: isolate, "ab_Abx_code": code})
                    retest = model.objects.get(**{fk: isolate, "ab_Retest_Abx_code": code})
                    self.assertEqual(getattr(main, main_field), expected[0])
                    self.assertEqual(getattr(retest, retest_field), expected[1])
                    self.assertIsNone(main.ab_Disk_value)
                    self.assertIsNone(main.ab_MIC_value)
                    self.assertIsNone(retest.ab_Retest_DiskValue)
                    self.assertIsNone(retest.ab_Retest_MICValue)

                # Repeat a save to ensure an existing RIS-only row is retained.
                with patch.object(module, form_name) as form, patch.object(
                    module, panel_name, return_value=self.antibiotics,
                ):
                    form.return_value.is_valid.return_value = True
                    form.return_value.save.return_value = isolate
                    form.return_value.changed_data = []
                    response = getattr(module, view)(self.request(data), isolate.pk)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(model.objects.filter(**{fk: isolate, "ab_Abx_code": "AMC_ND20"}).count(), 1)

    def test_results_tables_show_ris_only_entries_without_none(self):
        for model, fk, isolate, template in (
            (AntibioticEntry, "ab_idNum_referred", self.raw, "home/partials/raw_batch_rows.html"),
            (Final_AntibioticEntry, "ab_idNum_f_referred", self.final, "home_final/partials/final_batch_rows.html"),
        ):
            with self.subTest(template=template):
                model.objects.create(**{
                    fk: isolate, "ab_Antibiotic": "RIS-only sentinel",
                    "ab_Disk_enRIS": "R", "ab_MIC_enRIS": "S",
                    "ab_Retest_Antibiotic": "RIS-only retest",
                    "ab_Retest_Disk_enRIS": "I", "ab_Retest_MIC_enRIS": "R",
                })
                html = render_to_string(template, {"records": [isolate]})
                self.assertIn("RIS-only sentinel", html)
                self.assertIn("RIS-only retest", html)
                self.assertIn('enris-badge">R</strong>', html)
                self.assertIn('enris-badge">S</strong>', html)
                self.assertIn("Retest Disk:", html)
                self.assertIn("Retest MIC:", html)
                self.assertNotRegex(html, r"(?:Disk|MIC):\s*<strong>None")

    def test_printing_includes_ris_only_disk_and_mic(self):
        AntibioticPrintPanel.objects.create(name='E. coli', scope='Whonet_Org_Code', organism_code='ECO',
                                             test_codes=['AMC_ND20'])
        for model, fk, isolate in (
            (AntibioticEntry, "ab_idNum_referred", self.raw),
            (Final_AntibioticEntry, "ab_idNum_f_referred", self.final),
        ):
            model.objects.create(**{
                fk: isolate, "ab_Abx_code": "AMC_ND20", "ab_Disk_enRIS": "R",
                "ab_Retest_Abx_code": "AMC_ND20", "ab_Retest_Disk_enRIS": "I",
            })
            model.objects.create(**{
                fk: isolate, "ab_Abx_code": "AMK_NM", "ab_MIC_enRIS": "S",
                "ab_Retest_Abx_code": "AMK_NM", "ab_Retest_MIC_enRIS": "R",
            })
        self.final.f_Batch_id = self.batch
        self.final.save()
        for module, view_name, pk in (
            (raw_views, "generate_pdf", self.raw.pk),
            (raw_views, "generate_batch_pdf", self.batch.pk),
            (raw_views, "generate_batch_pdf_panel_old", self.batch.pk),
            (raw_views, "generate_batch_pdf_panel_gram_pos", self.batch.pk),
            (final_views, "generate_final_batch_pdf", self.batch.pk),
            (final_views, "generate_final_batch_pdf_panel_old", self.batch.pk),
        ):
            with self.subTest(view=view_name):
                template_contexts = []
                rendered_reports = []
                def capture_template(name):
                    template = get_template(name)
                    class CapturingTemplate:
                        def render(self, context):
                            template_contexts.append(context)
                            html = template.render(context)
                            rendered_reports.append(html)
                            return html
                    return CapturingTemplate()
                with patch.object(module, "get_template", side_effect=capture_template), patch.object(module.pisa, "CreatePDF"):
                    response = getattr(module, view_name)(self.request(), pk)
                self.assertEqual(response.status_code, 200)
                context = template_contexts[0]
                report = context["pages"][0][0] if "pages" in context else context
                site = dict(item for row in report["grouped_rows"] for item in row)
                retest = dict(item for row in report["grouped_ars_rows"] for item in row)
                self.assertEqual(list(site)[:2], ['AMC', 'AMK'])
                self.assertEqual(list(retest)[:2], ['AMC', 'AMK'])
                self.assertIsNotNone(site["AMC"]["disk"])
                self.assertIsNotNone(site["AMK"]["mic"])
                self.assertIsNotNone(retest["AMC"]["disk"])
                self.assertIsNotNone(retest["AMK"]["mic"])
                self.assertRegex(rendered_reports[0], r">\s*I\s*<")

    def test_unchanged_edit_preserves_historical_breakpoint_snapshot(self):
        from apps.home.models import BreakpointsTable
        from apps.home.breakpoint_associations import capture_breakpoint_snapshot

        abx = self.antibiotics[0]
        bp = BreakpointsTable.objects.create(
            Whonet_Abx=abx.Whonet_Abx, Guidelines="CLSI", Year="2025",
            Org="eco", Test_Method="DISK", R_val="14", I_val="15-17", S_val="18",
        )
        cases = (
            (raw_views, "edit_data", self.raw, AntibioticEntry, "ab_idNum_referred", "Referred_Form", "_raw_antibiotics_for_panel"),
            (final_views, "edit_final_data", self.final, Final_AntibioticEntry, "ab_idNum_f_referred", "FinalReferred_Form", "_final_antibiotics_for_panel"),
        )
        for module, view, isolate, model, fk, form_name, panel_name in cases:
            with self.subTest(view=view):
                bp.refresh_from_db()
                entry = model.objects.create(**{
                    fk: isolate, "ab_AccessionNo": "RIS-RAW" if module is raw_views else "RIS-FINAL",
                    "ab_Abx_code": abx.Whonet_Abx, "ab_Antibiotic": abx.Antibiotic,
                    "ab_Abx": abx.Abx_code, "ab_Disk_value": 18, "ab_Disk_enRIS": "S",
                    "site_disk_breakpoint": bp,
                })
                BreakpointsTable.objects.filter(pk=bp.pk).update(R_val="14", I_val="15-17", S_val="18")
                bp.refresh_from_db()
                capture_breakpoint_snapshot(entry, "site", "disk", bp)
                entry.save()
                original = entry.breakpoint_snapshots.copy()
                BreakpointsTable.objects.filter(pk=bp.pk).update(R_val="18", I_val="19-20", S_val="21")
                data = {"disk_" + abx.Whonet_Abx: "18", "disk_enris_" + abx.Whonet_Abx: "S"}
                with patch.object(module, form_name) as form, patch.object(
                    module, panel_name, return_value=[abx],
                ):
                    form.return_value.is_valid.return_value = True
                    form.return_value.save.return_value = isolate
                    form.return_value.changed_data = []
                    response = getattr(module, view)(self.request(data), isolate.pk)
                self.assertEqual(response.status_code, 302)
                entry.refresh_from_db()
                self.assertEqual(entry.breakpoint_snapshots, original)
                self.assertEqual(entry.ab_Disk_RIS, "S")
                self.assertEqual(entry.site_disk_breakpoint_id, bp.pk)

    def test_single_and_batch_copy_preserve_method_snapshots(self):
        from apps.home.models import BreakpointsTable
        from apps.home.breakpoint_associations import capture_breakpoint_snapshot

        entry = AntibioticEntry.objects.create(
            ab_idNum_referred=self.raw, ab_AccessionNo=self.raw.AccessionNo,
            ab_Abx_code="AMC_ND20", ab_Retest_Abx_code="AMC_ND20",
            ab_Disk_value=18, ab_MIC_value=16,
            ab_Retest_DiskValue=18, ab_Retest_MICValue=16,
            ab_Disk_enRIS="I", ab_MIC_enRIS="I",
            ab_Retest_Disk_enRIS="I", ab_Retest_MIC_enRIS="I",
        )
        references = {}
        for side, method, r, i, s in (
            ("site", "disk", "14", "15-17", "18"),
            ("site", "mic", "16", "8", "4"),
            ("retest", "disk", "18", "19-20", "21"),
            ("retest", "mic", "64", "32", "16"),
        ):
            bp = BreakpointsTable.objects.create(
                Whonet_Abx="AMC_ND20", Guidelines="CLSI", Year="2025",
                Org="eco", Test_Method=method.upper(), R_val=r, I_val=i, S_val=s,
            )
            field = f"{side}_{method}_breakpoint"
            setattr(entry, field, bp)
            references[field + "_id"] = bp.pk
            capture_breakpoint_snapshot(entry, side, method, bp)
            entry.ab_breakpoints_id.add(bp)
        entry.save()
        entry.refresh_from_db()
        expected = entry.breakpoint_snapshots
        BreakpointsTable.objects.filter(pk=references["site_disk_breakpoint_id"]).update(
            R_val="18", I_val="19-20", S_val="21")
        for view, pk in (
            (raw_views.copy_data_to_final, self.raw.pk),
            (raw_views.copy_batch_to_final, self.batch.pk),
        ):
            with self.subTest(view=view.__name__):
                with patch.object(raw_views, "can_manage_batch", return_value=True), patch.object(
                    raw_views, "_raw_verification_blocks_final_copy", return_value=False,
                ):
                    response = view(self.request(), pk)
                self.assertIn(response.status_code, (200, 302))
                final = Final_AntibioticEntry.objects.get(
                    ab_idNum_f_referred__f_AccessionNo=self.raw.AccessionNo,
                    ab_Abx_code="AMC_ND20",
                )
                self.assertEqual(final.breakpoint_snapshots, expected)
                for field, bp_id in references.items():
                    self.assertEqual(getattr(final, field), bp_id)
                self.assertEqual(set(final.ab_breakpoints_id.values_list("pk", flat=True)),
                                 set(references.values()))
                self.assertEqual((final.ab_Disk_RIS, final.ab_MIC_RIS,
                                  final.ab_Retest_Disk_RIS, final.ab_Retest_MIC_RIS),
                                 ("S", "R", "R", "S"))
                self.assertEqual((final.ab_Disk_enRIS, final.ab_MIC_enRIS,
                                  final.ab_Retest_Disk_enRIS, final.ab_Retest_MIC_enRIS),
                                 ("I", "I", "I", "I"))
