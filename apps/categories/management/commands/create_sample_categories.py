from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from apps.categories.models import Category
from apps.vendors.models import Vendor


class Command(BaseCommand):
    help = 'Create sample categories for KitchenWare'

    def add_arguments(self, parser):
        parser.add_argument('--vendor', help='Shop slug (defaults to the first shop)')

    def handle(self, *args, **options):
        vendor = Vendor.objects.filter(slug=options['vendor']).first() if options.get('vendor') else Vendor.objects.order_by('id').first()
        if vendor is None:
            raise CommandError('No shop found. Create one first, or pass --vendor <slug>.')
        # Create parent categories first
        categories_data = [
            # Parent categories (no parent)
            {'name': 'Kitchen Appliances', 'description': 'Large and small kitchen appliances', 'parent': None, 'sort_order': 1},
            {'name': 'Cookware', 'description': 'Pots, pans, and cooking vessels', 'parent': None, 'sort_order': 2},
            {'name': 'Kitchen Tools', 'description': 'Utensils and gadgets for cooking', 'parent': None, 'sort_order': 3},
            {'name': 'Tableware', 'description': 'Plates, bowls, glasses, and cutlery', 'parent': None, 'sort_order': 4},
            {'name': 'Storage & Organization', 'description': 'Food storage and kitchen organization', 'parent': None, 'sort_order': 5},
        ]

        # Create parent categories
        created_categories = {}
        for cat_data in categories_data:
            category, created = Category.objects.get_or_create(
                vendor=vendor,
                name=cat_data['name'],
                defaults={
                    'description': cat_data['description'],
                    'parent': cat_data['parent'],
                    'sort_order': cat_data['sort_order']
                }
            )
            created_categories[cat_data['name']] = category
            if created:
                self.stdout.write(
                    self.style.SUCCESS(f'Created parent category: {category.name} (ID: {category.id})')
                )
            else:
                self.stdout.write(
                    self.style.WARNING(f'Category already exists: {category.name} (ID: {category.id})')
                )

        # Now create subcategories
        subcategories_data = [
            # Kitchen Appliances subcategories
            {'name': 'Blenders', 'description': 'All types of blenders', 'parent': 'Kitchen Appliances', 'sort_order': 1},
            {'name': 'Coffee Makers', 'description': 'Coffee machines and makers', 'parent': 'Kitchen Appliances', 'sort_order': 2},
            {'name': 'Microwaves', 'description': 'Microwave ovens', 'parent': 'Kitchen Appliances', 'sort_order': 3},
            {'name': 'Food Processors', 'description': 'Food processing machines', 'parent': 'Kitchen Appliances', 'sort_order': 4},
            
            # Cookware subcategories
            {'name': 'Non-stick Pans', 'description': 'Non-stick frying and cooking pans', 'parent': 'Cookware', 'sort_order': 1},
            {'name': 'Stainless Steel Pots', 'description': 'Stainless steel cooking pots', 'parent': 'Cookware', 'sort_order': 2},
            {'name': 'Cast Iron', 'description': 'Cast iron cookware', 'parent': 'Cookware', 'sort_order': 3},
            {'name': 'Baking Dishes', 'description': 'Baking pans and dishes', 'parent': 'Cookware', 'sort_order': 4},
            
            # Kitchen Tools subcategories
            {'name': 'Knives', 'description': 'Kitchen knives and cutting tools', 'parent': 'Kitchen Tools', 'sort_order': 1},
            {'name': 'Measuring Tools', 'description': 'Measuring cups and spoons', 'parent': 'Kitchen Tools', 'sort_order': 2},
            {'name': 'Mixing Bowls', 'description': 'Bowls for mixing and preparation', 'parent': 'Kitchen Tools', 'sort_order': 3},
            {'name': 'Kitchen Gadgets', 'description': 'Small kitchen gadgets and tools', 'parent': 'Kitchen Tools', 'sort_order': 4},
            
            # Tableware subcategories
            {'name': 'Dinnerware Sets', 'description': 'Complete dinnerware sets', 'parent': 'Tableware', 'sort_order': 1},
            {'name': 'Glassware', 'description': 'Drinking glasses and stemware', 'parent': 'Tableware', 'sort_order': 2},
            {'name': 'Flatware', 'description': 'Forks, knives, and spoons', 'parent': 'Tableware', 'sort_order': 3},
            {'name': 'Serving Dishes', 'description': 'Platters and serving bowls', 'parent': 'Tableware', 'sort_order': 4},
            
            # Storage & Organization subcategories
            {'name': 'Food Containers', 'description': 'Food storage containers', 'parent': 'Storage & Organization', 'sort_order': 1},
            {'name': 'Spice Racks', 'description': 'Spice storage and organization', 'parent': 'Storage & Organization', 'sort_order': 2},
            {'name': 'Pantry Storage', 'description': 'Pantry organization solutions', 'parent': 'Storage & Organization', 'sort_order': 3},
            {'name': 'Drawer Organizers', 'description': 'Kitchen drawer organization', 'parent': 'Storage & Organization', 'sort_order': 4},
        ]

        # Create subcategories
        for subcat_data in subcategories_data:
            parent_category = created_categories.get(subcat_data['parent'])
            if parent_category:
                subcategory, created = Category.objects.get_or_create(
                vendor=vendor,
                    name=subcat_data['name'],
                    defaults={
                        'description': subcat_data['description'],
                        'parent': parent_category,
                        'sort_order': subcat_data['sort_order']
                    }
                )
                if created:
                    self.stdout.write(
                        self.style.SUCCESS(f'Created subcategory: {subcategory.name} (ID: {subcategory.id}) under {parent_category.name}')
                    )
                else:
                    self.stdout.write(
                        self.style.WARNING(f'Subcategory already exists: {subcategory.name} (ID: {subcategory.id})')
                    )

        self.stdout.write(
            self.style.SUCCESS(f'\nTotal categories created: {Category.objects.count()}')
        )
        
        # Display category hierarchy
        self.stdout.write(self.style.SUCCESS('\n=== Category Hierarchy ==='))
        parent_cats = Category.objects.filter(parent__isnull=True).order_by('sort_order')
        for parent in parent_cats:
            self.stdout.write(f'{parent.name} (ID: {parent.id})')
            children = parent.children.all().order_by('sort_order')
            for child in children:
                self.stdout.write(f'  └── {child.name} (ID: {child.id})')
