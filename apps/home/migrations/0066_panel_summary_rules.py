from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('home', '0065_whonetsynchistory')]
    operations = [
        migrations.AddField(
            model_name='antibioticprintpanel', name='pan_s_rules',
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
