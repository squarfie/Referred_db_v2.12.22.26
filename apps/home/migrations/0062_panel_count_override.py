from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('home', '0061_referral_criterion_antibiotic_panel'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [migrations.CreateModel(name='PanelCountOverride', fields=[
        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
        ('stage', models.CharField(choices=[('referral', 'Referable'), ('confirmatory', 'Confirmatory')], max_length=20)),
        ('included', models.BooleanField(blank=True, null=True)),
        ('updated_at', models.DateTimeField(auto_now=True)),
        ('version', models.PositiveIntegerField(default=1)),
        ('criterion', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to='home.referral_criteria')),
        ('panel', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to='home.antibioticprintpanel')),
        ('raw', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='panel_count_overrides', to='home.referred_data')),
        ('updated_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
    ], options={'constraints': [
        models.CheckConstraint(condition=(models.Q(panel__isnull=False, criterion__isnull=True) |
            models.Q(panel__isnull=True, criterion__isnull=False)), name='panel_count_exactly_one_rule'),
        models.UniqueConstraint(fields=('raw', 'stage', 'panel'), condition=models.Q(panel__isnull=False), name='unique_raw_stage_panel_count'),
        models.UniqueConstraint(fields=('raw', 'stage', 'criterion'), condition=models.Q(criterion__isnull=False), name='unique_raw_stage_criterion_count'),
    ]})]
