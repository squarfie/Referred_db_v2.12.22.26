"""Read-only preview of RIS based on the current breakpoint catalog."""
from apps.home.ris_calculation import calculate_entry_ris, determine_ris


def preview_missing_ris(entry, parent, resolver, *, retest=False, disk=False, final=False, specimen_resolver=None):
    """Return (status, proposed RIS, breakpoint).

    Never write interpretations or links. A catalog match is a new
    calculation, not proof of the originally applied breakpoint.
    """
    stored = getattr(entry, ("ab_Retest_" if retest else "ab_") + ("Disk_RIS" if disk else "MIC_RIS"))
    if stored:
        return "already_stored", "", None
    value = (entry.ab_Retest_DiskValue if disk else entry.ab_Retest_MICValue) if retest else (
        entry.ab_Disk_value if disk else entry.ab_MIC_value)
    if value is None:
        return "no_measurement", "", None
    calculated = calculate_entry_ris(entry, is_retest=retest, is_disk=disk)
    if calculated:
        return "saved_metadata", calculated, None
    side = "retest" if retest else "site"
    method = "disk" if disk else "mic"
    # Explicit, but unusable, sources must be reviewed before substituting a
    # catalog threshold. A snapshot can deliberately mark a missing breakpoint.
    if (side + "_" + method in (getattr(entry, "breakpoint_snapshots", {}) or {})
            or getattr(entry, side + "_" + method + "_breakpoint_id", None) is not None):
        return "unusable_explicit_metadata", "", None
    prefix = "f_" if final else ""
    org = getattr(parent, prefix + ("ars_OrgCode" if retest else "Site_Org"), None)
    date = getattr(parent, prefix + "Spec_Date", None)
    abx = entry.ab_Retest_Abx_code if retest else entry.ab_Abx_code
    if not (str(abx or "").strip() and str(org or "").strip() and getattr(date, "year", None)):
        return "missing_parent_context", "", None
    bp, reason = resolver(abx, date.year, org, method.upper())
    specimen_match = False
    if bp is None and specimen_resolver is not None and reason in ("specimen_specific_only", "future_year_only"):
        specimen = getattr(parent, prefix + "Spec_Type", None)
        group = getattr(specimen, "Specimen_Code_Grp", None)
        keys = tuple(sorted({str(getattr(obj, "Specimen_code", None) or "").strip().lower()
                             for obj in (specimen, group)} - {""}))
        bp, specimen_reason = specimen_resolver(abx, date.year, org, method.upper(), keys)
        if bp is None:
            return "specimen_preview_" + specimen_reason, "", None
        specimen_match = True
    if bp is None:
        return reason, "", None
    operand = "" if disk else (entry.ab_Retest_MIC_operand if retest else entry.ab_MIC_operand)
    result = determine_ris(value, bp.R_val, bp.I_val, bp.S_val, bp.SDD_val,
                           is_disk=disk, operand=operand)
    if not result:
        return ("specimen_matched_but_not_interpretable" if specimen_match else "matched_but_not_interpretable"), "", bp
    return ("specimen_catalog_proposed" if specimen_match else "catalog_proposed"), result, bp
