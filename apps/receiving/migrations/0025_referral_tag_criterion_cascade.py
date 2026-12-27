from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("receiving", "0024_laboratoryisolate_for_n439"),
        ("home", "0065_whonetsynchistory"),
    ]

    operations = [
        migrations.AlterField(
            model_name="laboratoryreferraltag",
            name="criterion",
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="home.referral_criteria"),
        ),
    ]
