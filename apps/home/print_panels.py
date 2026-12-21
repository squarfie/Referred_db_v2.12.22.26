"""Shared organism-panel selection for Raw and Final PDF reports."""
from .models import Antibiotic_List, AntibioticPrintPanel, Organism_List
from .arsp_panel_groups import arsp_group


class PrintPanels:
    def __init__(self, *, final=False):
        self.panels = {
            (panel.scope, panel.organism_code.upper()): panel.test_codes
            for panel in AntibioticPrintPanel.objects.filter(
                active=True, **{'final_enabled' if final else 'raw_enabled': True}
            )
        }
        self.antibiotics = {}
        self.organisms = {}
        if self.panels:
            self.antibiotics = {
                row.Whonet_Abx.upper(): row
                for row in Antibiotic_List.objects.exclude(Abx_code='')
            }

    def codes(self, organism_code, *, site):
        if not self.panels or not organism_code:
            return None
        key = organism_code.strip().lower()
        if key not in self.organisms:
            self.organisms[key] = Organism_List.objects.filter(Whonet_Org_Code__iexact=key).first()
        organism = self.organisms[key]
        for scope, _ in AntibioticPrintPanel.SCOPES:
            if scope == 'Whonet_Org_Code':
                code = key
            elif scope == 'ARSP_Group':
                code = arsp_group(organism)
            else:
                code = getattr(organism, scope, '')
            if not code:
                continue
            tests = self.panels.get((scope, code.upper()))
            if tests is None:
                continue
            rows = [self.antibiotics.get(test.upper()) for test in tests]
            if not any(rows):
                continue
            return list(dict.fromkeys(row.Abx_code.strip() for row in rows if row and
                                      (row.Show_Site if site else row.Show_Ars)))
        return None

    def align(self, site_org, ars_org, site_codes, ars_codes, encoded_codes,
              site_print_order, ars_print_order, fallback, *, capacity=58):
        site_panel = self.codes(site_org, site=True)
        ars_panel = self.codes(ars_org, site=False)
        if site_panel is None and ars_panel is None:
            return fallback(site_codes, ars_codes, site_print_order, ars_print_order)

        # The two printed panes share the same columns. Preserve encoded results
        # and existing catalog visibility, including results outside the panel.
        site_allowed, ars_allowed = set(site_print_order), set(ars_print_order)
        site = site_codes if site_panel is None else site_panel
        ars = ars_codes if ars_panel is None else ars_panel
        encoded = set(encoded_codes) & (site_allowed | ars_allowed)
        ordered = list(dict.fromkeys([*site, *ars, *[code for code in
                      [*site_print_order, *ars_print_order] if code in encoded]]))
        if len(ordered) > capacity:
            # Encoded antibiotics take precedence over blank panel columns.
            keep = set(encoded)
            for code in ordered:
                if len(keep) >= capacity:
                    break
                keep.add(code)
            ordered = [code for code in ordered if code in keep]
        return ordered
