from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('home', '0062_panel_count_override')]

    operations = [
        migrations.AddField(
            model_name='referral_criteria', name='quota_period',
            field=models.CharField(choices=[('year', 'Year'), ('month', 'Month')], default='year', max_length=5),
        ),
        migrations.AddField(
            model_name='referral_criteria', name='minimum_age',
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
    ]
