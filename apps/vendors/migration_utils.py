"""Helpers for the migrations that move existing single-shop data into the default vendor."""


def assign_default_vendor(app_label, model_name, field='vendor'):
    def run(apps, schema_editor):
        Model = apps.get_model(app_label, model_name)
        Vendor = apps.get_model('vendors', 'Vendor')
        orphans = Model.objects.filter(**{f'{field}__isnull': True})
        if not orphans.exists():
            return
        vendor = Vendor.objects.order_by('id').first() or Vendor.objects.create(name='KitchenWare', slug='kitchenware')
        orphans.update(**{field: vendor})
    return run
