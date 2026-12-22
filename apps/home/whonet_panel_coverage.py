"""Advisory WHONET coverage; never modifies panel assignments."""
from collections import defaultdict
from types import SimpleNamespace
from .arsp_panel_groups import arsp_group

SCOPE_TYPES = {'Whonet_Org_Code': 'WHONET_ORG_CODE', 'Genus_Code': 'GENUS_CODE',
               'Genus_Group': 'GENUS_GROUP', 'Species_Group': 'SPECIES_GROUP',
               'Family_Code': 'FAMILY_CODE'}


def panel_coverage(panel, organisms, coverage):
    """Return years by test for exact scopes and individual-organism ancestors.

    Group panels do not inherit member-specific breakpoints.
    """
    code = panel.organism_code.strip().upper()
    if panel.scope == 'ARSP_Group':
        members = [org for org in organisms if arsp_group(org) == code]
        if not members:
            return {}
        shared = None
        for member in members:
            member_code = (member.Whonet_Org_Code or '').strip().upper()
            if not member_code:
                return {}
            individual = SimpleNamespace(scope='Whonet_Org_Code', organism_code=member_code)
            pairs = {(test, year) for test, years in
                     panel_coverage(individual, organisms, coverage).items() for year in years}
            shared = pairs if shared is None else shared & pairs
            if not shared:
                return {}
        result = defaultdict(set)
        for test, year in shared:
            result[test].add(year)
        return {test: sorted(years, reverse=True) for test, years in result.items()}
    scopes = {(SCOPE_TYPES.get(panel.scope), code)}
    if panel.scope == 'Whonet_Org_Code':
        matches = [org for org in organisms
                   if (org.Whonet_Org_Code or '').strip().upper() == code]
        if len(matches) == 1:
            for field, scope in SCOPE_TYPES.items():
                value = (getattr(matches[0], field, '') or '').strip().upper()
                if value:
                    scopes.add((scope, value))
    result = defaultdict(set)
    for (scope, organism, test), years in coverage.items():
        if (scope, organism) in scopes:
            result[test].update(years)
    return {test: sorted(years, reverse=True) for test, years in result.items()}
