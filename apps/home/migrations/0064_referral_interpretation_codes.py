from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('home', '0063_panel_rule_counting_limits')]

    operations = [migrations.AlterField(
        model_name='referral_criteria', name='interpretation',
        field=models.CharField(blank=True, max_length=10, choices=[
            ('R', 'R'), ('I', 'I'), ('S', 'S'), ('SDD', 'SDD'), ('NS', 'NS'),
            ('I_R', 'I / R'), ('SDD_R', 'SDD / R'),
        ]),
    )]
