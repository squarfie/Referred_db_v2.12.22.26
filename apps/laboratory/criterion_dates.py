"""Effective ranges apply to referral dates, independently of report-year dates."""
from django.db.models import OuterRef, Subquery, Q, F
from django.db.models.functions import Coalesce
from apps.home.models import Referred_Data


def manual_referral_date_expression(prefix=''):
    raw_date = Referred_Data.objects.filter(
        AccessionNo=OuterRef(prefix + 'accession_number')).values('Referral_Date')[:1]
    return Coalesce(Subquery(raw_date), prefix + 'accession_range__date_referred')


def within_effective_dates(criterion, referral_date):
    if not criterion.effective_from and not criterion.effective_to:
        return True
    return bool(referral_date and
        (not criterion.effective_from or referral_date >= criterion.effective_from) and
        (not criterion.effective_to or referral_date <= criterion.effective_to))


def effective_manual_tags(tags):
    return tags.annotate(criterion_date=manual_referral_date_expression('isolate__')).filter(
        Q(criterion__effective_from__isnull=True) | Q(criterion__effective_from__lte=F('criterion_date')),
        Q(criterion__effective_to__isnull=True) | Q(criterion__effective_to__gte=F('criterion_date')))
