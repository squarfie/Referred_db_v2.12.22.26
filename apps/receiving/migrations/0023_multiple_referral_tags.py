from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("receiving", "0022_referral_tagging")]

    operations = [
        migrations.RemoveConstraint(
            model_name="laboratoryreferraltag",
            name="unique_isolate_referral_tag_stage",
        ),
        migrations.AddConstraint(
            model_name="laboratoryreferraltag",
            constraint=models.UniqueConstraint(
                fields=("isolate", "stage", "criterion"),
                name="unique_isolate_stage_criterion",
            ),
        ),
    ]
