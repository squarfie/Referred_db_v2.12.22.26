from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("home_final", "0028_final_raw_copy_review_flag"), ('home', '0057_explicit_breakpoint_references')]
    operations = [
        migrations.AddField(
            model_name='final_antibioticentry', name='site_disk_breakpoint',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='home.breakpointstable'),
        ),
        migrations.AddField(
            model_name='final_antibioticentry', name='site_mic_breakpoint',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='home.breakpointstable'),
        ),
        migrations.AddField(
            model_name='final_antibioticentry', name='retest_disk_breakpoint',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='home.breakpointstable'),
        ),
        migrations.AddField(
            model_name='final_antibioticentry', name='retest_mic_breakpoint',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='home.breakpointstable'),
        ),
    ]
