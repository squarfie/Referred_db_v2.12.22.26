"""Organism group mapping for the supplied 2025 ARSP panel workbook."""

ARSP_GROUPS = {
    'EBC': 'Enterobacterales excluding Salmonella and Shigella',
    'SAL_SHI': 'Salmonella and Shigella spp.',
    'PAE': 'Pseudomonas aeruginosa',
    'AC': 'Acinetobacter spp.',
    'PMA': 'Stenotrophomonas maltophilia',
    'NON_EBC': 'Other non-enterobacterales (excluding PAE, Acinetobacter and B. cepacia complex)',
    'STA': 'Staphylococcus spp.',
    'ENT': 'Enterococcus spp.',
    'HPI_HIN': 'Haemophilus influenzae and H. parainfluenzae',
    'NGO': 'Neisseria gonorrhoeae',
    'SPN': 'Streptococcus pneumoniae',
    'BS': 'Streptococcus beta-haemolytic group',
    'SVI': 'Streptococcus viridans group',
    'NME': 'Neisseria meningitidis',
    'AEC': 'Aerococcus spp.',
    'AER': 'Aeromonas spp.',
    'VIC': 'Vibrio cholerae',
}


def arsp_group(organism):
    if organism is None:
        return None
    code, genus, species, family, group = (
        (getattr(organism, field, '') or '').strip().upper() for field in
        ('Whonet_Org_Code', 'Genus_Code', 'Species_Group', 'Family_Code', 'Genus_Group')
    )
    if code in ('PAE', 'PMA', 'NGO', 'SPN', 'NME', 'VIC'):
        return code
    if code in ('HPI', 'HIN'):
        return 'HPI_HIN'
    if genus in ('SAL', 'SHI'):
        return 'SAL_SHI'
    if genus in ('STA', 'ENT', 'AEC', 'AER'):
        return genus
    if genus == 'AC-':
        return 'AC'
    if species == 'BS-':
        return 'BS'
    if species == 'SVI':
        return 'SVI'
    if family == 'EBC':
        return 'EBC'
    if group == 'NFR' and species != 'BCX' and code not in ('PCE', 'BCX'):
        return 'NON_EBC'
    return None
