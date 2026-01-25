#!/usr/bin/env python3
"""
Create one product per image with proper information
"""
import sqlite3
from pathlib import Path
from datetime import datetime

def create_products_from_images():
    print("\n" + "="*70)
    print("📦 CREATING PRODUCTS FROM IMAGES (1 Product = 1 Image)")
    print("="*70 + "\n")
    
    # Connect to database
    db_path = Path(__file__).parent / 'db.sqlite3'
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()
    
    # Get category ID (kitchenware)
    cursor.execute("SELECT id FROM categories_category WHERE name LIKE '%Kitchen%' OR name LIKE '%kitchen%' LIMIT 1")
    category_result = cursor.fetchone()
    
    if not category_result:
        # Create default category
        cursor.execute("""
            INSERT INTO categories_category 
            (name, description, is_active, sort_order, created_at, updated_at)
            VALUES ('Kitchenware', 'Kitchen products and accessories', 1, 0, datetime('now'), datetime('now'))
        """)
        conn.commit()
        category_id = cursor.lastrowid
        print(f"✅ Created category: Kitchenware (ID: {category_id})")
    else:
        category_id = category_result[0]
        print(f"✅ Using existing category ID: {category_id}")
    
    # Get all image files
    media_dir = Path(__file__).parent / 'media' / 'products'
    image_files = sorted([f for f in media_dir.glob('*') if f.suffix.lower() in ['.jpg', '.jpeg', '.png', '.gif']])
    
    print(f"🖼️  Found {len(image_files)} images\n")
    
    # Delete old test products and their images
    print("🗑️  Removing old test products...")
    cursor.execute("DELETE FROM products_productimage")
    cursor.execute("DELETE FROM products_product")
    conn.commit()
    print("✅ Cleaned up old data\n")
    
    confirm = input(f"⚠️  Ready to create {len(image_files)} products? (yes/no): ")
    
    if confirm.lower() not in ['yes', 'y']:
        print("\n❌ Operation cancelled.\n")
        conn.close()
        return
    
    print("\n" + "="*70)
    print("🚀 Creating products...")
    print("="*70 + "\n")
    
    # Product name patterns based on image names
    product_templates = {
        'pot': {'name': 'Cooking Pot', 'price': 125000, 'cost': 80000, 'unit': 'pcs'},
        'pan': {'name': 'Frying Pan', 'price': 85000, 'cost': 55000, 'unit': 'pcs'},
        'knife': {'name': 'Kitchen Knife', 'price': 45000, 'cost': 25000, 'unit': 'pcs'},
        'bowl': {'name': 'Mixing Bowl', 'price': 35000, 'cost': 20000, 'unit': 'pcs'},
        'tray': {'name': 'Baking Tray', 'price': 40000, 'cost': 25000, 'unit': 'pcs'},
        'plate': {'name': 'Dinner Plate', 'price': 15000, 'cost': 8000, 'unit': 'pcs'},
        'cup': {'name': 'Cup/Mug', 'price': 12000, 'cost': 6000, 'unit': 'pcs'},
        'spoon': {'name': 'Spoon Set', 'price': 25000, 'cost': 12000, 'unit': 'set'},
        'fork': {'name': 'Fork Set', 'price': 25000, 'cost': 12000, 'unit': 'set'},
        'glass': {'name': 'Drinking Glass', 'price': 8000, 'cost': 4000, 'unit': 'pcs'},
        'jug': {'name': 'Water Jug', 'price': 35000, 'cost': 18000, 'unit': 'pcs'},
        'container': {'name': 'Food Container', 'price': 20000, 'cost': 10000, 'unit': 'pcs'},
        'grater': {'name': 'Grater', 'price': 15000, 'cost': 8000, 'unit': 'pcs'},
        'peeler': {'name': 'Vegetable Peeler', 'price': 8000, 'cost': 4000, 'unit': 'pcs'},
        'opener': {'name': 'Bottle Opener', 'price': 10000, 'cost': 5000, 'unit': 'pcs'},
        'board': {'name': 'Cutting Board', 'price': 30000, 'cost': 15000, 'unit': 'pcs'},
        'rack': {'name': 'Dish Rack', 'price': 45000, 'cost': 25000, 'unit': 'pcs'},
        'basket': {'name': 'Storage Basket', 'price': 35000, 'cost': 18000, 'unit': 'pcs'},
    }
    
    created = 0
    
    for idx, image_file in enumerate(image_files, 1):
        try:
            image_name = image_file.stem.lower()
            
            # Determine product type from filename
            product_info = {'name': 'Kitchen Product', 'price': 50000, 'cost': 30000, 'unit': 'pcs'}
            for key, template in product_templates.items():
                if key in image_name:
                    product_info = template.copy()
                    break
            
            # Generate unique SKU
            sku = f"KW-{idx:04d}"
            
            # Product name with number
            product_name = f"{product_info['name']} #{idx}"
            
            # Random stock between 10-50
            import random
            stock = random.randint(10, 50)
            min_stock = 5
            
            # Insert product
            cursor.execute("""
                INSERT INTO products_product 
                (name, description, sku, category_id, price, cost_price, stock, min_stock, 
                unit, is_active, barcode, material, brand, supplier, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, datetime('now'), datetime('now'))
            """, (
                product_name,
                f"High quality {product_info['name'].lower()} for your kitchen needs",
                sku,
                category_id,
                product_info['price'],
                product_info['cost'],
                stock,
                min_stock,
                product_info['unit'],
                sku,
                'Stainless Steel',  # material
                'KitchenWare Pro',  # brand
                'Local Supplier'    # supplier
            ))
            
            product_id = cursor.lastrowid
            
            # Link image to product
            relative_path = f'products/{image_file.name}'
            cursor.execute("""
                INSERT INTO products_productimage 
                (product_id, image, is_primary, alt_text, created_at)
                VALUES (?, ?, 1, ?, datetime('now'))
            """, (product_id, relative_path, product_name))
            
            conn.commit()
            created += 1
            
            if created % 50 == 0:
                print(f"✅ Created {created}/{len(image_files)} products...")
                
        except Exception as e:
            print(f"❌ Error creating product for {image_file.name}: {e}")
    
    conn.close()
    
    print("\n" + "="*70)
    print("📊 CREATION SUMMARY")
    print("="*70)
    print(f"✅ Products created:   {created}")
    print(f"🖼️  Images linked:     {created}")
    print(f"📦 Category:          Kitchenware")
    print("="*70 + "\n")
    
    print("🎉 All done!")
    print(f"🌐 You now have {created} products, each with its own image!")
    print()

if __name__ == '__main__':
    try:
        create_products_from_images()
    except Exception as e:
        print(f"\n❌ Error: {e}\n")
        import traceback
        traceback.print_exc()
