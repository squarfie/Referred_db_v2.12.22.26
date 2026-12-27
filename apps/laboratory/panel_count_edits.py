"""Persist deliberate count adjustments without changing encoded AST results."""
import json

from django.core.exceptions import ValidationError

from apps.home.models import PanelCountOverride
from apps.receiving.models import ReceivingEvent
from .pan_s import automatic_pan_s, raw_cohort


def save_panel_count_changes(request, f, *, manual_rows=()):
    values = request.POST.getlist('auto_row')
    if not values:
        return 0
    if len(values) > f['page_size'] or any(not value.isdecimal() or len(value) > 18 for value in values):
        raise ValidationError('Select a valid page of encoded isolates.')
    ids = {int(value) for value in values}
    if len(ids) != len(values):
        raise ValidationError('Duplicate encoded isolate selection.')
    locked = list(raw_cohort(f).filter(pk__in=ids).order_by('pk').select_for_update())
    if len(locked) != len(ids):
        raise ValidationError('An encoded isolate is no longer part of the selected report.')
    _, _, rows = automatic_pan_s(f, matrix=True, raw_ids=ids)
    if len(rows) != len(ids):
        raise ValidationError('Automatic criteria changed. Reload the page.')
    reset = request.POST.get('auto_reset', '0')
    if reset not in ('0', '1'):
        raise ValidationError('Invalid automatic counting selection.')
    changed = 0
    for row in rows:
        original_n439 = request.POST.get(f'raw_original_n439_{row["id"]}')
        desired_n439 = request.POST.getlist(f'raw_n439_{row["id"]}')
        if original_n439 is not None or desired_n439:
            if (not row['n439_id'] or original_n439 not in ('0', '1') or desired_n439 not in ([], ['1']) or
                    request.POST.get(f'raw_n439_isolate_{row["id"]}') != str(row['n439_id'])):
                raise ValidationError('Invalid linked N439 selection. Reload the page.')
            if row['n439_id'] in manual_rows:
                if (request.POST.get(f'original_n439_{row["n439_id"]}') != original_n439 or
                        request.POST.getlist(f'n439_{row["n439_id"]}') != desired_n439):
                    raise ValidationError('N439 selections disagree between sections. Reload the page.')
            elif (original_n439 == '1') != bool(desired_n439):
                from .referral_monitoring import cohort
                isolate = cohort(f).select_for_update().get(pk=row['n439_id'])
                if isolate.for_n439 != (original_n439 == '1'):
                    raise ValidationError(f'{row["accession"]} N439 tag changed. Reload and try again.')
                isolate.for_n439 = bool(desired_n439)
                isolate.save(update_fields=['for_n439'])
                ReceivingEvent.objects.create(receipt=isolate.accession_range.laboratory_receiving.receipt,
                    event_type=ReceivingEvent.EventType.CORRECTED, performed_by=request.user,
                    remarks=f'FOR N439 tag for {row["accession"]}: {original_n439} → {int(bool(desired_n439))}')
                changed += 1
        try:
            original = json.loads(request.POST.get(f'auto_original_{row["id"]}', ''))
        except (ValueError, TypeError):
            raise ValidationError('Missing automatic count state. Reload the page.')
        if not isinstance(original, dict) or set(original) != set(row['state']):
            raise ValidationError('Automatic criteria changed. Reload the page.')
        selected = request.POST.getlist(f'auto_criterion_{row["id"]}')
        if len(selected) != len(set(selected)) or not set(selected).issubset(row['state']):
            raise ValidationError('Invalid automatic criterion selection.')
        for cell in row['cells']:
            key = cell['id']
            before = original[key]
            if not isinstance(before, dict) or set(before) != {'checked', 'automatic', 'version'} or (
                    type(before['checked']) is not bool or type(before['automatic']) is not bool or
                    type(before['version']) is not int or before['version'] < 0):
                raise ValidationError('Invalid automatic count state. Reload the page.')
            desired = key in selected
            if desired == before['checked'] and reset != '1':
                continue
            if before != row['state'][key]:
                raise ValidationError(f'{row["accession"]} results or count adjustments changed. Reload and try again.')
            if not cell['editable']:
                if desired:
                    raise ValidationError('This rule does not apply to the selected organism or stage.')
                if reset != '1':
                    continue
            target = {'panel_id': int(key.split('-')[1])} if key.startswith('panel-') else {
                'criterion_id': int(key.split('-')[1])}
            override = PanelCountOverride.objects.filter(raw_id=row['id'], stage=f['stage'], **target).first()
            included = None if desired == cell['automatic'] else desired
            if override is None and included is None:
                continue
            if override is not None and override.included == included:
                continue
            if override is None:
                override = PanelCountOverride(raw_id=row['id'], stage=f['stage'], **target)
            else:
                override.version += 1
            override.included = included
            override.updated_by = request.user
            override.save()
            changed += 1
    return changed
