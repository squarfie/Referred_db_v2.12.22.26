from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('home', '0053_antibioticentry_ab_for_n439')]
    operations = [migrations.AddField(model_name='antibiotic_list', name='For_N439', field=models.BooleanField(default=False))]
