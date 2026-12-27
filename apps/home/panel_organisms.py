"""Organism membership shared by print-panel previews and PDF selection."""
from .arsp_panel_groups import arsp_group


CATALOG_FIELDS = ('Whonet_Org_Code', 'Species_Group', 'Serovar_Group',
                  'Genus_Code', 'Genus_Group', 'Family_Code')


def rule_parts(rule):
    if not isinstance(rule, str) or '|' not in rule:
        return None
    scope, code = rule.split('|', 1)
    code = code.strip().upper()
    if scope not in (*CATALOG_FIELDS, 'ARSP_Group') or not code:
        return None
    return scope, code


def rule_matches(organism, rule):
    parts = rule_parts(rule)
    if organism is None or parts is None:
        return False
    scope, code = parts
    value = arsp_group(organism) if scope == 'ARSP_Group' else getattr(organism, scope, '')
    return str(value or '').strip().upper() == code


def matches_panel(organism, *, scope, code, include_rules=(), exclude_rules=()):
    if not isinstance(include_rules, (list, tuple)) or not isinstance(exclude_rules, (list, tuple)):
        return False
    includes = include_rules or [f'{scope}|{code}']
    # Malformed stored configuration must never broaden a printed panel.
    if any(rule_parts(rule) is None for rule in [*includes, *exclude_rules]):
        return False
    return (any(rule_matches(organism, rule) for rule in includes)
            and not any(rule_matches(organism, rule) for rule in exclude_rules))
