from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("home", "0056_arsp_workbook_panel_group")]
    operations = [
        migrations.AddField(
            model_name='antibioticentry', name='site_disk_breakpoint',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='home.breakpointstable'),
        ),
        migrations.AddField(
            model_name='antibioticentry', name='site_mic_breakpoint',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='home.breakpointstable'),
        ),
        migrations.AddField(
            model_name='antibioticentry', name='retest_disk_breakpoint',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='home.breakpointstable'),
        ),
        migrations.AddField(
            model_name='antibioticentry', name='retest_mic_breakpoint',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='home.breakpointstable'),
        ),
    ]
