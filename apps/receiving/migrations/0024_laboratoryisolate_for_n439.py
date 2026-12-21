from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("receiving", "0023_multiple_referral_tags")]

    operations = [
        migrations.AddField(
            model_name="laboratoryisolate",
            name="for_n439",
            field=models.BooleanField(default=False, help_text="Manual isolate-level N439 tag."),
        ),
    ]
