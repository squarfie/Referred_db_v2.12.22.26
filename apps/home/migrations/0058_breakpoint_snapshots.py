from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("home", "0057_explicit_breakpoint_references")]
    operations = [
        migrations.AddField(
            model_name="antibioticentry",
            name="breakpoint_snapshots",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
