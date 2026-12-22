"""Advisory WHONET coverage; never modifies panel assignments."""
from collections import defaultdict

SCOPE_TYPES = {'Whonet_Org_Code': 'WHONET_ORG_CODE', 'Genus_Code': 'GENUS_CODE',
               'Genus_Group': 'GENUS_GROUP', 'Species_Group': 'SPECIES_GROUP',
               'Family_Code': 'FAMILY_CODE'}


def panel_coverage(panel, organisms, coverage):
    """Return years by test for exact scopes and individual-organism ancestors.

    Group panels do not inherit member-specific breakpoints.
    """
    code = panel.organism_code.strip().upper()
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
