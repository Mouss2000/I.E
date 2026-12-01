import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('api', '0027_laboratory_profile')]

    operations = [
        migrations.CreateModel(
            name='EmployeeCertification',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('kind', models.CharField(choices=[('DIPLOME', 'Diplôme'), ('CERTIFICATION', 'Certification'), ('FORMATION', 'Formation')], default='CERTIFICATION', max_length=14)),
                ('title', models.CharField(max_length=160)),
                ('issuer', models.CharField(blank=True, max_length=160)),
                ('obtained_on', models.DateField()),
                ('expires_on', models.DateField(blank=True, null=True)),
                ('qualification', models.SlugField(blank=True, max_length=64)),
                ('notes', models.CharField(blank=True, max_length=300)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('employee', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='certifications', to='api.employeeprofile')),
            ],
            options={'ordering': ['employee_id', 'expires_on', 'pk']},
        ),
        migrations.AddConstraint(
            model_name='employeecertification',
            constraint=models.CheckConstraint(condition=models.Q(('expires_on__isnull', True), ('expires_on__gte', models.F('obtained_on')), _connector='OR'), name='certification_expiry_after_obtained'),
        ),
    ]
