from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('home', '0058_breakpoint_snapshots')]
    operations = [
        migrations.AddField(model_name='antibioticprintpanel', name='include_rules',
                            field=models.JSONField(blank=True, default=list)),
        migrations.AddField(model_name='antibioticprintpanel', name='exclude_rules',
                            field=models.JSONField(blank=True, default=list)),
    ]
