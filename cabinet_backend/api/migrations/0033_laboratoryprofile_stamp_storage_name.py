from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0032_productionlot_supplier_lot'),
    ]

    operations = [
        migrations.AddField(
            model_name='laboratoryprofile',
            name='stamp_storage_name',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
    ]
