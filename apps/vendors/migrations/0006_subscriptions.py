import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

KINDS = [('free', 'Free'), ('trial', 'Trial'), ('paid', 'Paid')]


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('vendors', '0005_exchange_rate_buying'),
    ]

    operations = [
        # Shops from before subscriptions stay free; new ones start on a trial
        migrations.AddField(
            model_name='vendor', name='subscription',
            field=models.CharField(choices=KINDS, default='free', max_length=5),
        ),
        migrations.AlterField(
            model_name='vendor', name='subscription',
            field=models.CharField(choices=KINDS, default='trial', max_length=5),
        ),
        migrations.AddField(
            model_name='vendor', name='subscription_ends_on',
            field=models.DateField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name='Plan',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('monthly_price', models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True, validators=[django.core.validators.MinValueValidator(0)])),
                ('yearly_price', models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True, validators=[django.core.validators.MinValueValidator(0)])),
                ('trial_days', models.PositiveSmallIntegerField(default=14, validators=[django.core.validators.MaxValueValidator(365)])),
                ('grace_days', models.PositiveSmallIntegerField(default=5, validators=[django.core.validators.MaxValueValidator(60)])),
                ('how_to_pay', models.TextField(blank=True, max_length=1000)),
            ],
        ),
        migrations.CreateModel(
            name='SubscriptionPayment',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('period', models.CharField(choices=[('monthly', 'One month'), ('yearly', 'One year')], max_length=7)),
                ('amount', models.DecimalField(decimal_places=2, max_digits=12, validators=[django.core.validators.MinValueValidator(0)])),
                ('method', models.CharField(choices=[('cash', 'Cash'), ('mobile', 'Mobile money'), ('bank', 'Bank transfer')], max_length=10)),
                ('reference', models.CharField(blank=True, max_length=100)),
                ('starts_on', models.DateField()),
                ('ends_on', models.DateField()),
                ('previous_kind', models.CharField(max_length=5)),
                ('previous_ends_on', models.DateField(null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('cancelled_at', models.DateTimeField(null=True)),
                ('recorded_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('vendor', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='subscription_payments', to='vendors.vendor')),
            ],
            options={'ordering': ['-created_at', '-id']},
        ),
    ]
