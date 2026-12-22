import logging

from django.conf import settings
from django.http import HttpResponseForbidden
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from .permissions import ROLE_ADMIN, ROLE_CHECKER, get_user_roles, role_required
from .whonet_resources import FILES, resource_directory, synchronize


logger = logging.getLogger(__name__)


@role_required(ROLE_ADMIN, ROLE_CHECKER)
@require_http_methods(['GET', 'POST'])
def whonet_settings(request):
    context = {'files': FILES, 'directory': resource_directory()}
    can_apply = ROLE_ADMIN in get_user_roles(request.user) and getattr(settings, 'WHONET_WEB_SYNC_ENABLED', False)
    context['can_apply'] = can_apply
    try:
        apply = request.method == 'POST'
        if apply and not can_apply:
            return HttpResponseForbidden('WHONET synchronization is not enabled for this user.')
        if apply and request.POST.get('confirm') != 'yes':
            raise ValueError('Explicit confirmation is required before synchronization.')
        digest, counts = synchronize(apply=apply, expected_digest=request.POST.get('digest', '') if apply else None)
        context.update(digest=digest, counts=counts, applied=apply)
        if apply:
            logger.info('WHONET synchronization user_id=%s digest=%s counts=%s', request.user.pk, digest, counts)
        context['reference_cards'] = [
            {'name': 'Organisms', 'icon': 'fa-bug', 'filename': FILES[0],
             'retained': counts.get('Existing organisms retained', 0), 'new': counts.get('New organisms', 0)},
            {'name': 'Antibiotic tests', 'icon': 'fa-pills', 'filename': FILES[1],
             'retained': counts.get('Existing antibiotic tests retained', 0), 'new': counts.get('New antibiotic tests', 0)},
            {'name': 'Breakpoints', 'icon': 'fa-chart-line', 'filename': FILES[2],
             'retained': counts.get('Existing matching breakpoints retained', 0), 'new': counts.get('New breakpoints', 0)},
        ]
        context['review_rows'] = [(label, count) for label, count in counts.items()
                                  if 'skipped' in label or 'differences' in label]
        context['new_total'] = sum(card['new'] for card in context['reference_cards'])
    except (OSError, ValueError) as exc:
        context['error'] = str(exc)
    return render(request, 'settings/whonet_resources.html', context)
