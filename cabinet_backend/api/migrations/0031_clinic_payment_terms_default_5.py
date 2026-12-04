import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    """New practices default to 5 days of payment terms; existing practices keep their value."""
    dependencies = [('api', '0030_remove_legacy_configuration')]

    operations = [
        migrations.AlterField(
            model_name='partnerclinic',
            name='payment_terms_days',
            field=models.PositiveSmallIntegerField(default=5, validators=[django.core.validators.MaxValueValidator(120)]),
        ),
    ]
