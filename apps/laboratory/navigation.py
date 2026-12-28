"""Keep filter context on known same-site laboratory pages."""
from urllib.parse import urlencode, urlsplit
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme


def return_url(request):
    value = request.POST.get('next') or request.GET.get('next') or ''
    if (value.startswith('/') and not value.startswith('//')
            and urlsplit(value).path.startswith(reverse('laboratory_biobank_list').rsplit('/', 2)[0] + '/')
            and url_has_allowed_host_and_scheme(value, allowed_hosts={request.get_host()},
                                                require_https=request.is_secure())):
        return value
    return ''


def detail_url(request, isolate_id, *, main_lab=False):
    url = reverse('main_lab_isolate_detail' if main_lab else 'laboratory_isolate_detail', args=[isolate_id])
    origin = return_url(request)
    params = {'next': origin} if origin else {}
    area = request.POST.get('area') or request.GET.get('area')
    if area in ('processing', 'identification', 'biobank'):
        params['area'] = area
    if (request.POST.get('history') or request.GET.get('history')) == '1':
        params['history'] = '1'
    return url + ('?' + urlencode(params) if params else '')


def processing_save_url(request, isolate_id):
    """Inline worksheet forms stay there; ordinary isolate saves stay on the form."""
    origin = return_url(request)
    if origin and urlsplit(origin).path.endswith('/laboratory/'):
        return origin
    return detail_url(request, isolate_id)


def batch_return_url(request, isolate, readiness):
    """Return to a batch view that still includes this isolate after processing."""
    from .workflow import bench_a_pre_handoff_group
    path = reverse('laboratory_batch_detail', args=[isolate.accession_range_id])
    area = request.GET.get('area')
    if area not in ('processing', 'identification', 'biobank'):
        area = 'identification' if isolate.status in ('id_pending', 'id_testing') else 'processing'
    params = {'area': area}
    if readiness['ready'] and isolate.status in ('ready_for_biobank', 'biobanked'):
        params['area'] = 'biobank'
    elif area == 'biobank' or (area == 'processing' and bench_a_pre_handoff_group(isolate) is None):
        params.update(area='processing', history='1')
    if request.GET.get('history') == '1':
        params['history'] = '1'
    origin = return_url(request)
    if origin and urlsplit(origin).path != path:
        params['next'] = origin
    return path + '?' + urlencode(params)
