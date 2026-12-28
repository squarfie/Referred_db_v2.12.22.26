"""Batch-level readiness for final banking; temporary Site ID storage is separate."""
from .models import LaboratoryIsolate


def batch_banking_readiness(accession, items=None):
    items = list(items) if items is not None else list(
        accession.isolate_records.select_related('biobank').all())
    viable = [item for item in items if item.status != LaboratoryIsolate.Status.NON_VIABLE]
    def completed(item):
        bank = getattr(item, 'biobank', None)
        return bool(item.lyophilization_completed_at and bank and bank.date_harvested
                    and bank.date_lyophilized and bank.date_harvested <= bank.date_lyophilized)
    done = sum(completed(item) for item in viable)
    total = max(accession.isolate_count, len(items)) - (len(items) - len(viable))
    ready = bool(viable and len(items) == accession.isolate_count and done == len(viable))
    pending = sum(item.status == LaboratoryIsolate.Status.READY_FOR_BIOBANK
                  and item.identification_source == 'main_lab' for item in viable)
    return {'ready': ready, 'completed': done, 'total': total,
            'remaining': total - done,
            'pending_banking': pending, 'accession': accession,
            'message': 'Complete harvest and lyophilization details for every viable isolate in this batch before biobanking.'}
