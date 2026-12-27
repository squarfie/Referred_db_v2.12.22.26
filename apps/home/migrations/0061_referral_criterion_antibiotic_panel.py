import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('home', '0060_print_panel_pan_s')]
    operations = [migrations.AddField(model_name='referral_criteria', name='antibiotic_panel',
        field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
            related_name='referral_criteria', to='home.antibioticprintpanel'))]
