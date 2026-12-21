from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from .permissions import ROLE_ADMIN, ROLE_CHECKER, role_required
from .whonet_resources import FILES, resource_directory, synchronize


@role_required(ROLE_ADMIN, ROLE_CHECKER)
@require_http_methods(['GET', 'POST'])
def whonet_settings(request):
    context = {'files': FILES, 'directory': resource_directory()}
    try:
        apply = request.method == 'POST'
        digest, counts = synchronize(apply=apply, expected_digest=request.POST.get('digest', '') if apply else None)
        context.update(digest=digest, counts=counts, applied=apply)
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
