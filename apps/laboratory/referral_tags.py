from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Lower, Trim
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.home.models import Referral_Criteria
from apps.receiving.models import LaboratoryIsolate, LaboratoryReferralTag, ReceivingEvent
from .navigation import detail_url
from .permissions import can_access_main_lab, can_review_id_results


def stage_organism(isolate, stage):
    if stage == LaboratoryReferralTag.Stage.REFERRAL:
        return (isolate.site_organism_code or "").strip()
    if isolate.identification_source == "main_lab":
        return (isolate.approved_organism_code or "").strip()
    return ""


def organism_criteria(code):
    code = (code or "").strip().lower()
    if not code:
        return Referral_Criteria.objects.none()
    return Referral_Criteria.objects.filter(antibiotic_panel__isnull=True).annotate(
        catalog_code=Lower(Trim("organism__Whonet_Org_Code")),
        legacy_code=Lower(Trim("Ref_Org_Code")),
    ).filter(
        Q(catalog_code=code) | Q(organism__isnull=True, legacy_code=code)
    ).select_related("category", "organism").order_by("category", "report_label", "Ref_Crit_Code", "pk")


def matching_criteria(isolate, stage):
    availability = ("available_for_referral" if stage == LaboratoryReferralTag.Stage.REFERRAL
                    else "available_for_confirmatory")
    from .criterion_dates import manual_referral_date_expression
    referral_date = LaboratoryIsolate.objects.filter(pk=isolate.pk).annotate(
        criterion_date=manual_referral_date_expression()).values_list('criterion_date', flat=True).first()
    choices = organism_criteria(stage_organism(isolate, stage)).filter(
        is_active=True, **{availability: True}
    )
    if referral_date is None:
        return choices.filter(effective_from__isnull=True, effective_to__isnull=True)
    return choices.filter(Q(effective_from__isnull=True) | Q(effective_from__lte=referral_date),
                          Q(effective_to__isnull=True) | Q(effective_to__gte=referral_date))


def can_edit_stage(user, stage):
    return (can_access_main_lab(user) if stage == LaboratoryReferralTag.Stage.CONFIRMATORY
            else can_review_id_results(user))


def referral_tag_context(isolate, stage, can_edit):
    tags = list(isolate.referral_tags.all())
    saved = [tag for tag in tags if tag.stage == stage]
    choices = list(matching_criteria(isolate, stage))
    available_ids = {item.pk for item in choices}
    return {
        "tagging_stage": stage,
        "tagging_stage_title": LaboratoryReferralTag.Stage(stage).label,
        "tagging_organism_code": stage_organism(isolate, stage),
        "tagging_choices": choices,
        "tagging_choice_ids": available_ids,
        "saved_referral_tags": saved,
        "saved_tag_ids": {tag.criterion_id for tag in saved},
        "unavailable_tags": [tag for tag in saved if tag.criterion_id not in available_ids
                             or tag.organism_code.lower() != stage_organism(isolate, stage).lower()],
        "other_referral_tags": [tag for tag in tags if tag.stage != stage],
        "can_edit_referral_tag": can_edit,
    }


def replace_referral_tags(isolate, stage, selections, user):
    """Called with the isolate locked inside an atomic transaction."""
    from django.core.exceptions import ValidationError

    if any(not value.isdecimal() or len(value) > 18 for value in selections):
        raise ValidationError("Select valid referral criteria.")
    selected = {int(value) for value in selections}
    old = {tag.criterion_id: tag for tag in isolate.referral_tags.filter(stage=stage)}
    choices = {item.pk: item for item in matching_criteria(isolate, stage)}
    additions = selected - old.keys()
    if not additions <= choices.keys():
        raise ValidationError("A selected criterion is unavailable for this organism or stage.")
    removed = old.keys() - selected
    if not additions and not removed:
        return
    for pk in removed:
        old[pk].delete()
    for pk in additions:
        criterion = choices[pk]
        LaboratoryReferralTag.objects.create(
            isolate=isolate, stage=stage, criterion=criterion,
            organism_code=stage_organism(isolate, stage),
            criterion_code=criterion.Ref_Crit_Code or "",
            report_label=criterion.report_label or criterion.Ref_Crit_Code or "",
            tagged_by=user, tagged_at=timezone.now(),
        )
    before = ", ".join(f"{old[pk].organism_code}: {old[pk].report_label}" for pk in sorted(old)) or "Not tagged"
    after = ", ".join(
        f"{tag.organism_code}: {tag.report_label}"
        for tag in isolate.referral_tags.filter(stage=stage).order_by("criterion_id")
    ) or "Not tagged"
    ReceivingEvent.objects.create(
        receipt=isolate.accession_range.laboratory_receiving.receipt,
        event_type=ReceivingEvent.EventType.CORRECTED, performed_by=user,
        remarks=f"{LaboratoryReferralTag.Stage(stage).label} tag for {isolate.accession_number}: {before} → {after}",
    )


@login_required
@require_POST
@transaction.atomic
def save_referral_tag(request, isolate_id, stage):
    from django.core.exceptions import ValidationError
    if stage not in LaboratoryReferralTag.Stage.values or not can_edit_stage(request.user, stage):
        return HttpResponseForbidden()
    isolate = get_object_or_404(LaboratoryIsolate.objects.select_for_update(), pk=isolate_id)
    destination = detail_url(request, isolate_id, main_lab=stage == "confirmatory")
    try:
        replace_referral_tags(isolate, stage, [v for v in request.POST.getlist("criterion") if v], request.user)
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
    else:
        messages.success(request, "Referral criteria saved.")
    return redirect(destination)
