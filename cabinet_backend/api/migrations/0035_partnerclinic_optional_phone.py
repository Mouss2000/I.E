from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0034_prescription_dentist_remarks'),
    ]

    operations = [
        migrations.AlterField(
            model_name='partnerclinic',
            name='contact_phone',
            field=models.CharField(blank=True, default='', max_length=30),
        ),
    ]
