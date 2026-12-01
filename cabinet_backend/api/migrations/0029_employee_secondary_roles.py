from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('api', '0028_employee_certification')]

    operations = [
        migrations.AddField(
            model_name='employeeprofile',
            name='secondary_roles',
            field=models.JSONField(blank=True, default=list),
        ),
    ]
