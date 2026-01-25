#!/usr/bin/env python3
"""
Link uploaded images to products - Simple SQL approach
"""
import sqlite3
from pathlib import Path

def link_images():
    print("\n" + "="*70)
    print("🔗 LINKING IMAGES TO PRODUCTS (Direct Database)")
    print("="*70 + "\n")
    
    # Connect to database
    db_path = Path(__file__).parent / 'db.sqlite3'
    if not db_path.exists():
        print(f"❌ Database not found: {db_path}")
        return
    
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()
    
    # Get all products
    cursor.execute("SELECT id, name FROM products_product ORDER BY id")
    products = cursor.fetchall()
    
    print(f"📦 Found {len(products)} products in database")
    
    if not products:
        print("❌ No products found! Please create products first.")
        conn.close()
        return
    
    # Get all image files
    media_dir = Path(__file__).parent / 'media' / 'products'
    image_files = sorted([f for f in media_dir.glob('*') if f.suffix.lower() in ['.jpg', '.jpeg', '.png', '.gif']])
    
    print(f"🖼️  Found {len(image_files)} images in media/products")
    print()
    
    if not image_files:
        print("❌ No images found in media/products folder!")
        conn.close()
        return
    
    confirm = input("⚠️  Ready to link images to products? (yes/no): ")
    
    if confirm.lower() not in ['yes', 'y']:
        print("\n❌ Operation cancelled.\n")
        conn.close()
        return
    
    print("\n" + "="*70)
    print("🚀 Starting linking process...")
    print("="*70 + "\n")
    
    linked = 0
    skipped = 0
    
    # Strategy: Distribute images evenly across products
    images_per_product = len(image_files) // len(products)
    remainder = len(image_files) % len(products)
    
    print(f"📊 Strategy: ~{images_per_product} images per product")
    print()
    
    image_index = 0
    
    for product_idx, (product_id, product_name) in enumerate(products):
        # Calculate how many images this product should get
        num_images = images_per_product + (1 if product_idx < remainder else 0)
        
        product_images_added = 0
        
        for i in range(num_images):
            if image_index >= len(image_files):
                break
                
            image_file = image_files[image_index]
            image_index += 1
            
            # Check if this image already exists for this product
            cursor.execute("""
                SELECT COUNT(*) FROM products_productimage 
                WHERE product_id = ? AND image LIKE ?
            """, (product_id, f'%{image_file.name}%'))
            
            if cursor.fetchone()[0] > 0:
                skipped += 1
                continue
            
            # Check if this product already has images (for is_primary)
            cursor.execute("""
                SELECT COUNT(*) FROM products_productimage 
                WHERE product_id = ?
            """, (product_id,))
            
            is_primary = (cursor.fetchone()[0] == 0)
            
            # Insert ProductImage entry
            try:
                relative_path = f'products/{image_file.name}'
                
                cursor.execute("""
                    INSERT INTO products_productimage 
                    (product_id, image, is_primary, alt_text, created_at)
                    VALUES (?, ?, ?, ?, datetime('now'))
                """, (product_id, relative_path, is_primary, product_name))
                
                conn.commit()
                linked += 1
                product_images_added += 1
                
            except Exception as e:
                print(f"⚠️  Error linking {image_file.name}: {e}")
        
        if product_images_added > 0:
            print(f"✅ {product_name}: Added {product_images_added} images")
    
    conn.close()
    
    print("\n" + "="*70)
    print("📊 LINKING SUMMARY")
    print("="*70)
    print(f"✅ Successfully linked:  {linked}")
    print(f"⏭️  Skipped (existing):  {skipped}")
    print(f"📦 Products updated:    {len(products)}")
    print("="*70 + "\n")
    
    print("🎉 All done!")
    print("🌐 You can now view products with images on your website!")
    print()

if __name__ == '__main__':
    try:
        link_images()
    except Exception as e:
        print(f"\n❌ Error: {e}\n")
        import traceback
        traceback.print_exc()
