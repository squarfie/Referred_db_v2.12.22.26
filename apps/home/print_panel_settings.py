import json
from collections import defaultdict
from types import SimpleNamespace

from django import forms
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from .models import Antibiotic_List, AntibioticPrintPanel, Organism_List
from .arsp_panel_groups import ARSP_GROUPS
from .whonet_resources import synchronize
from .whonet_panel_coverage import panel_coverage
from .permissions import ROLE_ADMIN, ROLE_CHECKER, role_required
from .panel_organisms import CATALOG_FIELDS, matches_panel


class PrintPanelForm(forms.ModelForm):
    scope_key = forms.ChoiceField(label='Organism group or organism')
    test_codes = forms.MultipleChoiceField(label='Panel antibiotic tests')
    include_rules = forms.MultipleChoiceField(label='Included organism groups / organisms', required=False)
    exclude_rules = forms.MultipleChoiceField(label='Excluded organism groups / organisms', required=False)

    class Meta:
        model = AntibioticPrintPanel
        fields = ('name', 'scope_key', 'test_codes', 'include_rules', 'exclude_rules',
                  'raw_enabled', 'final_enabled', 'active', 'pan_s_enabled')
        widgets = {'name': forms.TextInput(attrs={'class': 'form-control'})}
        labels = {'name': 'Antibiotic panel name', 'raw_enabled': 'Raw report printing',
                  'final_enabled': 'Final report printing', 'active': 'Panel enabled',
                  'pan_s_enabled': 'Automatic PAN-S counting'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        scopes = []
        # Group choices lead the setup workflow; print matching precedence stays
        # in AntibioticPrintPanel.SCOPES and is not changed by the editor order.
        scope_order = sorted(AntibioticPrintPanel.SCOPES,
                             key=lambda item: (item[0] != 'ARSP_Group', item[0] == 'Whonet_Org_Code'))
        for field, label in scope_order:
            if field == 'ARSP_Group':
                scopes.append(('ARSP panel groups (2025 workbook)', [(f'{field}|{code}', f'{code} — {name}') for code, name in ARSP_GROUPS.items()]))
                continue
            rows = Organism_List.objects.exclude(**{field: ''}).exclude(**{field + '__isnull': True})
            if field == 'Whonet_Org_Code':
                options = [(f'{field}|{code.upper()}', f'{code.upper()} — {name}')
                           for code, name in rows.order_by('Whonet_Org_Code').values_list(field, 'Organism')]
            else:
                codes = sorted({code.upper() for code in rows.values_list(field, flat=True)})
                options = [(f'{field}|{code}', code) for code in codes]
            scopes.append((f'WHONET catalog · {label}', options))
        self.fields['scope_key'].choices = [('', 'Select organism or group'), *scopes]
        self.fields['scope_key'].widget.attrs.update({'class': 'form-control'})
        known_rules = {value for _, options in scopes for value, _ in options}
        for name in ('include_rules', 'exclude_rules'):
            saved_rules = getattr(self.instance, name) or []
            retained = [(rule, f'{rule} — unavailable in catalog') for rule in saved_rules
                        if isinstance(rule, str) and rule not in known_rules]
            self.fields[name].choices = [*scopes, ('Saved references (unavailable)', retained)] if retained else scopes
            self.fields[name].widget.attrs.update({'class': 'form-control', 'size': 5,
                                                  'data-skip-auto-clear': 'true'})
        self.catalog = list(Antibiotic_List.objects.exclude(Abx_code='').exclude(Whonet_Abx='')
                            .filter(Test_Method__in=['DISK', 'MIC']).order_by('Antibiotic', 'Whonet_Abx'))
        choices = [(row.Whonet_Abx, f'{row.Whonet_Abx} — {row.Antibiotic} ({row.Test_Method})') for row in self.catalog]
        known = {code for code, _ in choices}
        if self.instance.pk:
            choices.extend((code, f'{code} — unavailable in catalog')
                           for code in self.instance.test_codes if code not in known)
        self.fields['test_codes'].choices = choices
        if self.instance.pk:
            self.initial['scope_key'] = f'{self.instance.scope}|{self.instance.organism_code}'
            self.initial['include_rules'] = self.instance.include_rules or [self.initial['scope_key']]
            self.initial['exclude_rules'] = self.instance.exclude_rules
        if self.instance.pk and not self.is_bound:
            self.initial['test_codes'] = self.instance.test_codes
        self.selected_tests = self['test_codes'].value() or []
        self.rules_submitted = self.is_bound and any(
            name in self.data for name in ('organism_rules', 'include_rules', 'exclude_rules'))

    def clean(self):
        cleaned = super().clean()
        scope_key = cleaned.get('scope_key')
        if scope_key:
            scope, code = scope_key.split('|', 1)
            if AntibioticPrintPanel.objects.filter(scope=scope, organism_code=code).exclude(pk=self.instance.pk).exists():
                self.add_error('scope_key', 'A panel already exists for this organism or group. Edit that panel instead.')
            self.instance.scope = scope
            self.instance.organism_code = code
        if self.rules_submitted:
            if not cleaned.get('include_rules'):
                self.add_error('include_rules', 'Select at least one organism or group to include.')
            for name in ('include_rules', 'exclude_rules'):
                if name in cleaned:
                    cleaned[name] = list(dict.fromkeys(cleaned[name]))
        else:
            # Older clients and the bulk antibiotic grid do not edit membership.
            cleaned['include_rules'] = self.instance.include_rules
            cleaned['exclude_rules'] = self.instance.exclude_rules
        tests = cleaned.get('test_codes', [])
        if self.is_bound and 'pan_s_settings' not in self.data:
            cleaned['pan_s_enabled'] = self.instance.pan_s_enabled
        if cleaned.get('pan_s_enabled'):
            valid_tests = {row.Whonet_Abx for row in self.catalog}
            if not tests or any(test not in valid_tests for test in tests):
                self.add_error('test_codes', 'PAN-S requires a nonempty panel of available disk or MIC tests.')
        selected = [row for row in self.catalog if row.Whonet_Abx in tests]
        if len({row.Abx_code.upper() for row in selected}) > 58:
            self.add_error('test_codes', 'Choose at most 58 distinct antibiotics for the two-row report layout.')
        if not cleaned.get('raw_enabled') and not cleaned.get('final_enabled') and not cleaned.get('pan_s_enabled'):
            self.add_error(None, 'Select a printing stage or automatic PAN-S counting.')
        cleaned['test_codes'] = list(dict.fromkeys(tests))
        return cleaned


@role_required(ROLE_ADMIN, ROLE_CHECKER)
@require_http_methods(['GET', 'POST'])
def print_panel_settings(request, pk=None):
    panel = get_object_or_404(AntibioticPrintPanel, pk=pk) if pk else None
    selected_scope = request.GET.get('scope', '') if request.method == 'GET' else ''
    if panel is None and '|' in selected_scope:
        scope, code = selected_scope.split('|', 1)
        if scope in dict(AntibioticPrintPanel.SCOPES):
            panel = AntibioticPrintPanel.objects.filter(scope=scope, organism_code__iexact=code).first()
    if request.method == 'POST' and request.POST.get('action') == 'delete':
        if panel is None:
            return JsonResponse({'error': 'Select a panel to delete.'}, status=400)
        try:
            with transaction.atomic():
                panel.delete()
        except ProtectedError:
            messages.error(request, 'This panel is used by referral criteria. Disable it or change those criteria before deleting it.')
            return redirect('print_panel_edit', pk=panel.pk)
        messages.success(request, 'Antibiotic print panel deleted.')
        return redirect('print_panel_settings')
    form = PrintPanelForm(request.POST if request.method == 'POST' else None, instance=panel)
    scope_choices = [(label, options) for label, options in form.fields['scope_key'].choices
                     if isinstance(options, (list, tuple))]
    scope_labels = {value: label for _, options in scope_choices for value, label in options}
    if selected_scope in scope_labels and panel is None:
        form.initial.update(scope_key=selected_scope,
                            name=scope_labels[selected_scope].split(' — ', 1)[-1],
                            include_rules=[selected_scope])
    if request.method == 'GET' and 'preview_scope' in request.GET:
        try:
            preview_scope = form.fields['scope_key'].clean(request.GET['preview_scope'])
            includes = form.fields['include_rules'].clean(request.GET.getlist('include_rules'))
            excludes = form.fields['exclude_rules'].clean(request.GET.getlist('exclude_rules'))
            if not includes:
                raise forms.ValidationError('Select at least one organism or group to include.')
        except forms.ValidationError as exc:
            return JsonResponse({'error': ' '.join(exc.messages)}, status=400)
        scope, code = preview_scope.split('|', 1)
        organisms = Organism_List.objects.only(*CATALOG_FIELDS, 'Organism').order_by('Whonet_Org_Code')
        matched = [{'code': org.Whonet_Org_Code.upper(), 'name': org.Organism}
                   for org in organisms if matches_panel(org, scope=scope, code=code,
                                                         include_rules=includes, exclude_rules=excludes)]
        return JsonResponse({'total': len(matched), 'organisms': matched[:200],
                             'has_more': len(matched) > 200})
    if request.method == 'GET' and 'coverage_scope' in request.GET:
        scope_key = request.GET['coverage_scope']
        valid = {value for _, options in form.fields['scope_key'].choices
                 if isinstance(options, (list, tuple)) for value, _ in options}
        if scope_key not in valid:
            return JsonResponse({'error': 'Select a valid organism or group.'}, status=400)
        scope, code = scope_key.split('|', 1)
        eligible = []
        try:
            synchronize(apply=False, coverage=eligible)
        except (OSError, ValueError):
            return JsonResponse({'error': 'WHONET reference coverage is unavailable.'}, status=503)
        coverage = defaultdict(set)
        for kind, organism, test, year in eligible:
            coverage[(kind, organism.upper(), test.upper())].add(year)
        years = panel_coverage(SimpleNamespace(scope=scope, organism_code=code),
                               list(Organism_List.objects.all()), coverage)
        return JsonResponse({'coverage': {row.Whonet_Abx: years[row.Whonet_Abx.upper()]
                                          for row in form.catalog if row.Whonet_Abx.upper() in years}})
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                form.save()
        except IntegrityError:
            form.add_error('scope_key', 'A panel already exists for this organism or group.')
        else:
            messages.success(request, 'Antibiotic print panel saved.')
            return redirect('print_panel_settings')
    labels = dict(form.fields['test_codes'].choices)
    return render(request, 'settings/antibiotic_print_panels.html', {
        'form': form, 'panel': panel, 'panels': AntibioticPrintPanel.objects.all(),
        'available_tests': form.fields['test_codes'].choices,
        'selected_tests': [(code, labels.get(code, code)) for code in form.selected_tests],
        'scope_choices': scope_choices,
        'selected_scope': form['scope_key'].value() or '',
        'selected_scope_label': scope_labels.get(form['scope_key'].value(), ''),
    })


@role_required(ROLE_ADMIN, ROLE_CHECKER)
@require_http_methods(['GET', 'POST'])
def print_panel_matrix(request):
    catalog = list(Antibiotic_List.objects.exclude(Abx_code='').exclude(Whonet_Abx='')
                   .filter(Test_Method__in=['DISK', 'MIC']).order_by('Antibiotic', 'Whonet_Abx'))
    by_code = {row.Whonet_Abx: row for row in catalog}
    if request.method == 'POST':
        try:
            changes = json.loads(request.POST.get('changes', '[]'))
            if not isinstance(changes, list) or len(changes) > 50000:
                raise ValueError('Invalid panel changes.')
            grouped = {}
            for change in changes:
                if not isinstance(change, dict) or type(change.get('panel')) is not int or not isinstance(change.get('code'), str) or type(change.get('checked')) is not bool:
                    raise ValueError('Invalid panel assignment.')
                assignments = grouped.setdefault(change['panel'], {})
                if change['code'] in assignments:
                    raise ValueError('Duplicate panel assignment.')
                assignments[change['code']] = change['checked']
            with transaction.atomic():
                panels = {panel.pk: panel for panel in AntibioticPrintPanel.objects.select_for_update().filter(pk__in=grouped)}
                if set(panels) != set(grouped):
                    raise ValueError('A selected panel no longer exists. Refresh the grid.')
                for pk, assignments in grouped.items():
                    panel = panels[pk]
                    previous = panel.test_codes
                    if any(code not in by_code and (checked or code not in previous) for code, checked in assignments.items()):
                        raise ValueError('An antibiotic test is no longer available in the catalog.')
                    # Existing test sequence is authoritative; append newly selected tests in catalog order.
                    updated = [code for code in previous if assignments.get(code, True)]
                    updated.extend(code for code in by_code if assignments.get(code) and code not in updated)
                    if not updated:
                        raise ValueError(f'{panel.name}: select at least one antibiotic test.')
                    if len({by_code[code].Abx_code.upper() for code in updated if code in by_code}) > 58:
                        raise ValueError(f'{panel.name}: select at most 58 distinct antibiotics.')
                    panel.test_codes = updated
                    panel.save(update_fields=['test_codes'])
        except (ValueError, TypeError) as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f'Updated {len(grouped)} panel(s).')
        return redirect('print_panel_matrix')

    panels = list(AntibioticPrintPanel.objects.all())
    memberships = {panel.pk: set(panel.test_codes) for panel in panels}
    missing = sorted(set().union(*memberships.values()) - set(by_code))
    coverage = defaultdict(set)
    coverage_error = ''
    if request.GET.get('coverage') == '1' and panels:
        eligible = []
        try:
            synchronize(apply=False, coverage=eligible)
        except (OSError, ValueError):
            coverage_error = 'WHONET reference coverage is unavailable.'
        else:
            for scope, organism, test, year in eligible:
                coverage[(scope, organism.upper(), test.upper())].add(year)
    organisms = list(Organism_List.objects.all()) if coverage else []
    panel_years = {panel.pk: panel_coverage(panel, organisms, coverage) for panel in panels}
    rows = []
    for code in [*by_code, *missing]:
        antibiotic = by_code.get(code)
        rows.append({'code': code, 'name': antibiotic.Antibiotic if antibiotic else 'Unavailable in catalog',
                     'method': antibiotic.Test_Method if antibiotic else '', 'potency': antibiotic.Potency if antibiotic else '',
                     'available': antibiotic is not None,
                     'cells': [(panel.pk, code in memberships[panel.pk],
                                panel_years[panel.pk].get(code.upper(), []))
                               for panel in panels]})
    return render(request, 'settings/antibiotic_panel_matrix.html', {'panels': panels, 'rows': rows, 'coverage_enabled': request.GET.get('coverage') == '1', 'coverage_error': coverage_error})
