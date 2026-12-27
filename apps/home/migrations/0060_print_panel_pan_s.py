from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('home', '0059_print_panel_organism_rules')]
    operations = [migrations.AddField(
        model_name='antibioticprintpanel', name='pan_s_enabled',
        field=models.BooleanField(default=False),
    )]
