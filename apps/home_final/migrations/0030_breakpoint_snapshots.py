from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("home_final", "0029_explicit_breakpoint_references")]
    operations = [
        migrations.AddField(
            model_name="final_antibioticentry",
            name="breakpoint_snapshots",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
