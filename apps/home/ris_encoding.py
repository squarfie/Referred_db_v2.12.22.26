"""Keep legacy emerging/alert fields independent of RIS breakpoint selection."""


def apply_legacy_encoding_flags(entry, disk_rule, mic_rule, *, retest=False, final=False):
    """Preserve the existing MIC-over-DISK legacy flag precedence.

    These references are *not* used for calculation or saved as a new
    interpretation association. Specimen-restricted flag evaluation elsewhere
    is not modified here.
    """
    alert_field = "ab_Retest_AlertMIC" if retest else "ab_AlertMIC"
    alert_value = "ab_Retest_Alert_val" if retest else "ab_Alert_val"
    setattr(entry, alert_value,
            mic_rule.Alert_val if mic_rule is not None and getattr(entry, alert_field) else "")
    if not retest:
        return
    rule = mic_rule if mic_rule is not None else disk_rule
    entry.ab_Org_Flag = bool(rule and rule.Emerging_Org_Flag)
    entry.ab_Abx_Flag = bool(rule and rule.Emerging_Abx_Flag)
    if final:
        entry.ab_Abx_Phenotype = (rule.Emerging_Pheno_Flag or "") if rule else ""
        # The existing Final edit workflow does not assign phenotype_other.
    else:
        entry.ab_Abx_Phenotype = rule.Emerging_Pheno_Flag if rule else None
        entry.ab_Abx_Phenotype_Other = rule.Emerging_Pheno_Flag_Other if rule else None
