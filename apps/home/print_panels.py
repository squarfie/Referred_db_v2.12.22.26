"""Shared organism-panel selection for Raw and Final PDF reports."""
from types import SimpleNamespace

from .models import Antibiotic_List, AntibioticPrintPanel, Organism_List
from .arsp_panel_groups import arsp_group
from .panel_organisms import matches_panel


class PrintPanels:
    def __init__(self, *, final=False, summary=False):
        from django.db.models import Q
        stage = Q(final_enabled=True) if final else Q(raw_enabled=True)
        if summary:
            stage |= Q(pan_s_enabled=True, raw_enabled=False, final_enabled=False)
        panels = list(AntibioticPrintPanel.objects.filter(stage, active=True).order_by('pk'))
        self.panels = {(panel.scope, panel.organism_code.upper()): panel.test_codes for panel in panels}
        self.panel_rules = {(panel.scope, panel.organism_code.upper()):
                            (panel.include_rules, panel.exclude_rules) for panel in panels}
        self.panel_objects = {(panel.scope, panel.organism_code.upper()): panel for panel in panels}
        self.antibiotics = {}
        self.organisms = {}
        if self.panels:
            self.antibiotics = {
                row.Whonet_Abx.upper(): row
                for row in Antibiotic_List.objects.exclude(Abx_code='')
            }

    def selected_panel(self, organism_code, *, strict=False):
        if not self.panels or not organism_code:
            return None
        key = organism_code.strip().lower()
        if key not in self.organisms:
            self.organisms[key] = Organism_List.objects.filter(Whonet_Org_Code__iexact=key).first()
        # Historical encoded organisms may no longer have a catalog row. Their
        # explicit organism panels must still preserve RIS-only report columns.
        organism = self.organisms[key] or SimpleNamespace(Whonet_Org_Code=key)
        for scope, _ in AntibioticPrintPanel.SCOPES:
            if scope == 'Whonet_Org_Code':
                code = key
            elif scope == 'ARSP_Group':
                code = arsp_group(organism)
            else:
                code = getattr(organism, scope, '')
            candidates = []
            for panel_key, tests in self.panels.items():
                if panel_key[0] != scope:
                    continue
                includes, excludes = self.panel_rules[panel_key]
                if not matches_panel(organism, scope=scope, code=panel_key[1],
                                     include_rules=includes, exclude_rules=excludes):
                    continue
                rows = [self.antibiotics.get(str(test).upper()) for test in tests] if isinstance(tests, list) else []
                if strict or any(rows):
                    candidates.append((panel_key[1], panel_key))
            direct = [panel_key for panel_code, panel_key in candidates
                      if panel_code == str(code or '').strip().upper()]
            if direct:
                return direct[0]
            if len(candidates) == 1:
                return candidates[0][1]
            if len(candidates) > 1:
                # Conflicting custom memberships use the existing report layout;
                # never select one of two equally specific panels arbitrarily.
                return None
        return None

    def codes(self, organism_code, *, site):
        key = self.selected_panel(organism_code)
        if key is None:
            return None
        rows = [self.antibiotics.get(test.upper()) for test in self.panels[key]]
        return list(dict.fromkeys(row.Abx_code.strip() for row in rows if row and
                                 (row.Show_Site if site else row.Show_Ars)))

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
