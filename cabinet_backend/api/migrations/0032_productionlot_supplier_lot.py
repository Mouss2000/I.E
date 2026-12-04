from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('api', '0031_clinic_payment_terms_default_5')]

    operations = [
        migrations.AddField(model_name='productionlot', name='supplier_lot',
                            field=models.CharField(blank=True, default='', max_length=80)),
    ]
