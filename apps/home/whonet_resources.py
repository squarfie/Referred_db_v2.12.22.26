"""Import the bundled WHONET catalogs into the existing reference tables."""
import csv
from decimal import Decimal
import hashlib
import io
import re
from collections import Counter, defaultdict
from pathlib import Path

from django.conf import settings
from django.db import transaction

from .models import Antibiotic_List, BreakpointsTable, Organism_List


FILES = ('Organisms.txt', 'Antibiotics.txt', 'Breakpoints.txt')
ORG_FIELDS = ('Replaced_by', 'Organism', 'Organism_Type', 'Family_Code', 'Genus_Group',
              'Genus_Code', 'Species_Group', 'Serovar_Group', 'Kingdom', 'Phylum',
              'Class', 'Order', 'Family', 'Genus')
ORG_TYPES = {'WHONET_ORG_CODE', 'GENUS_CODE', 'GENUS_GROUP', 'SPECIES_GROUP', 'FAMILY_CODE'}
NUMBER = r'\d+(?:\.\d+)?'


def resource_directory():
    return Path(getattr(settings, 'WHONET_RESOURCE_DIR', Path(settings.BASE_DIR) / 'Resources'))


def read_resources(directory):
    tables = []
    digest = hashlib.sha256()
    required = [set(x.upper() for x in ORG_FIELDS) | {'WHONET_ORG_CODE', 'TAXONOMIC_STATUS'},
                {'WHONET_ABX_CODE', 'ANTIBIOTIC', 'CLASS', 'SUBCLASS', 'POTENCY'},
                {'GUIDELINES', 'YEAR', 'TEST_METHOD', 'POTENCY', 'ORGANISM_CODE',
                 'ORGANISM_CODE_TYPE', 'BREAKPOINT_TYPE', 'HOST', 'SITE_OF_INFECTION',
                 'WHONET_ABX_CODE', 'WHONET_TEST', 'R', 'I', 'SDD', 'S'}]
    for filename, columns in zip(FILES, required):
        content = (directory / filename).read_bytes()
        digest.update(filename.encode())
        digest.update(content)
        reader = csv.DictReader(io.StringIO(content.decode('utf-8-sig')), delimiter='\t')
        if not columns.issubset(reader.fieldnames or []):
            raise ValueError(f'{filename}: required columns are missing.')
        rows = []
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f'{filename}: malformed row {reader.line_num}.')
            rows.append({key: value.strip() for key, value in row.items()})
        if not rows:
            raise ValueError(f'{filename}: no reference records.')
        tables.append(rows)
    return digest.hexdigest(), tables


def breakpoint_key(year, org, test, method):
    return str(year).strip(), org.upper(), test.upper(), method.upper()


def normalized_potency(value):
    # Normalize typography only; never equate units or combination doses.
    return re.sub(r'\s+', '', (value or '').casefold().replace('μ', 'µ'))


def antibiotic_identity_issue(abx, base, method, potency):
    if abx is None:
        return 'Missing antibiotic reference'
    if (abx.Abx_code or '').upper() != base:
        return 'Base code mismatch'
    if (abx.Test_Method or '').upper() != method:
        return 'Test method mismatch'
    if method == 'DISK':
        expected = normalized_potency(potency)
        actual = normalized_potency(abx.Potency)
        # Legacy unitless single-dose disk potency is stored in micrograms.
        if re.fullmatch(NUMBER, actual):
            actual += 'µg'
        def canonical_single_dose(value):
            match = re.fullmatch(f'({NUMBER})µg', value)
            return (Decimal(match.group(1)), 'µg') if match else value
        expected = canonical_single_dose(expected)
        actual = canonical_single_dose(actual)
        if not expected or not actual:
            return 'Missing disk potency'
        if expected != actual:
            return 'Disk potency mismatch'
    return ''


@transaction.atomic
def synchronize(directory=None, *, apply=False, expected_digest=None, review=None, coverage=None):
    digest, (organisms, antibiotics, breakpoints) = read_resources(directory or resource_directory())
    if expected_digest is not None and digest != expected_digest:
        raise ValueError('Reference files changed. Preview the updated files before synchronizing.')
    counts = Counter()

    def record(category, **values):
        if review is not None:
            review[category].append(values)

    existing_orgs = {obj.Whonet_Org_Code.lower(): obj for obj in Organism_List.objects.all()}
    existing_abx = {obj.Whonet_Abx.upper(): obj for obj in Antibiotic_List.objects.all()}
    existing_bp = defaultdict(list)
    for obj in BreakpointsTable.objects.filter(Guidelines__iexact='CLSI'):
        if (obj.Spec_code or '').strip():
            continue
        existing_bp[breakpoint_key(obj.Year, obj.Org or '', obj.Whonet_Abx or obj.Antibiotic_list_id or '', obj.Test_Method)].append(obj)

    grouped = defaultdict(list)
    for row in organisms:
        if row['WHONET_ORG_CODE'] and row['ORGANISM']:
            grouped[row['WHONET_ORG_CODE'].lower()].append(row)
    new_orgs = []
    for code, rows in sorted(grouped.items()):
        preferred = [row for row in rows if row['TAXONOMIC_STATUS'] == 'C'] or rows
        values = [{field: row[field.upper()] for field in ORG_FIELDS} for row in preferred]
        if any(value != values[0] for value in values[1:]):
            counts['Ambiguous organism codes skipped'] += 1
            record('ambiguous_organisms', code=code, candidates=repr(values))
            continue
        if code in existing_orgs:
            counts['Existing organisms retained'] += 1
            continue
        for field in Organism_List.UPPERCASE_CODE_FIELDS:
            values[0][field] = values[0][field].upper()
        new_orgs.append(Organism_List(Whonet_Org_Code=code, **values[0]))
        record('new_organisms', code=code, **values[0])
    counts['New organisms'] = len(new_orgs)

    catalog = defaultdict(list)
    for row in antibiotics:
        catalog[row['WHONET_ABX_CODE'].upper()].append(row)
    tests = defaultdict(set)
    candidates = defaultdict(set)
    for row in breakpoints:
        method, test, base = row['TEST_METHOD'], row['WHONET_TEST'].upper(), row['WHONET_ABX_CODE'].upper()
        if row['GUIDELINES'] != 'CLSI' or row['HOST'] != 'Human' or row['BREAKPOINT_TYPE'] != 'Human' or method not in ('DISK', 'MIC'):
            counts['Other breakpoint scopes skipped'] += 1
            continue
        if test and base in catalog:
            tests[test].add((base, method, row['POTENCY']))
        if row['SITE_OF_INFECTION'] or row['ORGANISM_CODE_TYPE'] not in ORG_TYPES:
            counts['Conditional or unsupported organism scope skipped'] += 1
            continue
        r, i, sdd, s = (row[field] for field in ('R', 'I', 'SDD', 'S'))
        i = '' if i == '-' else i
        sdd = '' if sdd == '-' else sdd
        # The shared RIS engine supports explicit numeric I and SDD intervals.
        number = r'\d+' if method == 'DISK' else NUMBER
        if (not re.fullmatch(number, r) or not re.fullmatch(number, s)
                or (i and not re.fullmatch(f'{number}(?:-{number})?', i))
                or (sdd and not re.fullmatch(f'{number}(?:-{number})?', sdd))
                or any(float(v.split('-')[0]) > float(v.split('-')[-1])
                       for v in (i, sdd) if v)
                or not row['YEAR'].isdigit() or not row['ORGANISM_CODE'] or not test
                or (float(r) <= float(s) if method == 'MIC' else float(r) >= float(s))):
            counts['Unsupported threshold rows skipped'] += 1
            continue
        key = breakpoint_key(row['YEAR'], row['ORGANISM_CODE'], test, method)
        candidates[key].add((base, row['POTENCY'], row['ORGANISM_CODE_TYPE'], r, i, sdd, s))

    new_abx = {}
    ambiguous_tests = set()
    for test, variants in sorted(tests.items()):
        if len(variants) != 1:
            counts['Ambiguous antibiotic tests skipped'] += 1
            ambiguous_tests.add(test)
            record('ambiguous_antibiotics', test=test, reason='Conflicting test variants', candidates=repr(sorted(variants)))
            continue
        base, method, potency = next(iter(variants))
        descriptions = {(row['ANTIBIOTIC'], row['CLASS'], row['SUBCLASS']) for row in catalog[base]}
        if len(descriptions) != 1:
            counts['Ambiguous antibiotic tests skipped'] += 1
            ambiguous_tests.add(test)
            record('ambiguous_antibiotics', test=test, reason='Conflicting descriptions', candidates=repr(sorted(descriptions)))
            continue
        if test in existing_abx:
            counts['Existing antibiotic tests retained'] += 1
            continue
        name, drug_class, subclass = next(iter(descriptions))
        record('new_antibiotics', test=test, base=base, method=method, potency=potency, name=name, drug_class=drug_class, subclass=subclass)
        new_abx[test] = Antibiotic_List(Whonet_Abx=test, Abx_code=base, Test_Method=method,
            Potency=potency, Antibiotic=name, Class=drug_class, Subclass=subclass, Guidelines='CLSI',
            Disk_Abx=method == 'DISK', Show=False, Retest=False, Show_Site=False, Show_Ars=False,
            Show_Panel=False, Show_All=False)
    counts['New antibiotic tests'] = len(new_abx)

    new_bp = []
    for key, variants in sorted(candidates.items()):
        if len(variants) != 1:
            counts['Ambiguous breakpoint keys skipped'] += 1
            year, org, test, method = key
            record('ambiguous_breakpoints', year=year, organism=org, test=test, method=method, candidates=repr(sorted(variants)))
            continue
        year, org, test, method = key
        base, potency, org_type, r, i, sdd, s = next(iter(variants))
        abx = existing_abx.get(test) or new_abx.get(test)
        # Existing references may disambiguate method and potency, but never
        # resolve a test code shared by different antibiotic base codes.
        conflicting_bases = len({variant[0] for variant in tests[test]}) > 1
        issue = ('Conflicting antibiotic base codes' if conflicting_bases else
                 antibiotic_identity_issue(abx, base, method, potency))
        if issue:
            counts['Breakpoint without compatible antibiotic skipped'] += 1
            record('unmatched_breakpoints', reason=issue, existing_potency=abx.Potency if abx else '', year=year, organism=org, test=test, method=method, base=base, potency=potency, organism_type=org_type, R=r, I=i, SDD=sdd, S=s, existing_base=abx.Abx_code if abx else '', existing_method=abx.Test_Method if abx else '')
            continue
        if key in existing_bp:
            if any((obj.R_val, obj.I_val, obj.SDD_val, obj.S_val) != (r, i, sdd, s) for obj in existing_bp[key]):
                counts['Existing breakpoint differences retained'] += 1
                record('breakpoint_differences', year=year, organism=org, test=test, method=method, potency=potency, organism_type=org_type, R=r, I=i, SDD=sdd, S=s, existing=repr([(obj.pk, obj.R_val, obj.I_val, obj.SDD_val, obj.S_val) for obj in existing_bp[key]]))
            else:
                counts['Existing matching breakpoints retained'] += 1
                if coverage is not None and all((obj.Org_Code_type or '').upper() == org_type for obj in existing_bp[key]):
                    coverage.append((org_type, org, test, year))
            continue
        if coverage is not None:
            coverage.append((org_type, org, test, year))
        record('new_breakpoints', year=year, organism=org, test=test, method=method, base=base, potency=potency, organism_type=org_type, R=r, I=i, SDD=sdd, S=s)
        new_bp.append(BreakpointsTable(Guidelines='CLSI', Year=year, Org=org, Org_Code_type=org_type,
            Test_Method=method, Potency=potency, Abx_code=base, Antibiotic=abx.Antibiotic,
            Whonet_Abx=abx.Whonet_Abx, Antibiotic_list_id=abx.Whonet_Abx, Disk_Abx=method == 'DISK',
            R_val=r, I_val=i, SDD_val=sdd, S_val=s))
    counts['New breakpoints'] = len(new_bp)
    if apply:
        Organism_List.objects.bulk_create(new_orgs, batch_size=500)
        Antibiotic_List.objects.bulk_create(new_abx.values(), batch_size=500)
        BreakpointsTable.objects.bulk_create(new_bp, batch_size=500)
    return digest, dict(counts)
