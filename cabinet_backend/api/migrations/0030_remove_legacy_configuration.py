from django.db import migrations


class Migration(migrations.Migration):
    """Legacy configuration screen removed (2 Dec 2026). The three tables were empty in every
    laboratory; staff, machines and stock are managed by EmployeeProfile, Machine and Inventory."""
    dependencies = [('api', '0029_employee_secondary_roles')]

    operations = [
        migrations.DeleteModel(name='StaffMember'),
        migrations.DeleteModel(name='Equipment'),
        migrations.DeleteModel(name='StockItem'),
    ]
