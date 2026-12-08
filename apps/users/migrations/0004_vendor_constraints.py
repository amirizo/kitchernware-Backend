from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0003_backfill_vendor'),
    ]

    operations = [
        migrations.AddIndex(
            model_name='user',
            index=models.Index(fields=['vendor', 'role'], name='users_user_vendor_role_idx'),
        ),
        migrations.AddConstraint(
            model_name='user',
            constraint=models.UniqueConstraint(fields=('vendor', 'employee_id'), name='unique_employee_id_per_vendor'),
        ),
    ]
