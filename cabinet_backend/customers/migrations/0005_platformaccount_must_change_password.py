from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('customers', '0004_authenticated_platform_sessions')]

    operations = [
        migrations.AddField(
            model_name='platformaccount',
            name='must_change_password',
            field=models.BooleanField(default=False),
        ),
    ]
