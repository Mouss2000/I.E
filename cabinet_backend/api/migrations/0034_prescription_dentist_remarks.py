from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0033_laboratoryprofile_stamp_storage_name'),
    ]

    operations = [
        migrations.AddField(
            model_name='prescription',
            name='dentist_remarks',
            field=models.JSONField(blank=True, default=list),
        ),
    ]
