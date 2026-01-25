#!/usr/bin/env python3
"""
Link uploaded images to products in database
"""
import os
import sys
import django
from pathlib import Path

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'kitchenware.settings.production')
sys.path.insert(0, str(Path(__file__).parent))
django.setup()

from apps.products.models import Product, ProductImage
from django.core.files import File

def link_images_to_products():
    print("\n" + "="*70)
    print("🔗 LINKING IMAGES TO PRODUCTS")
    print("="*70 + "\n")
    
    # Get all products
    products = Product.objects.all()
    print(f"📦 Found {products.count()} products in database")
    
    if not products.exists():
        print("❌ No products found! Please create products first.")
        return
    
    # Get all image files in media/products
    media_dir = Path(__file__).parent / 'media' / 'products'
    image_files = sorted([f for f in media_dir.glob('*') if f.suffix.lower() in ['.jpg', '.jpeg', '.png', '.gif']])
    
    print(f"🖼️  Found {len(image_files)} images in media/products")
    print()
    
    if not image_files:
        print("❌ No images found in media/products folder!")
        return
    
    confirm = input("⚠️  Ready to link images to products? (yes/no): ")
    
    if confirm.lower() not in ['yes', 'y']:
        print("\n❌ Operation cancelled.\n")
        return
    
    print("\n" + "="*70)
    print("🚀 Starting linking process...")
    print("="*70 + "\n")
    
    linked = 0
    skipped = 0
    
    # Strategy: Distribute images evenly across products
    products_list = list(products)
    images_per_product = len(image_files) // len(products_list)
    remainder = len(image_files) % len(products_list)
    
    print(f"📊 Strategy: ~{images_per_product} images per product")
    print()
    
    image_index = 0
    
    for product_idx, product in enumerate(products_list):
        # Calculate how many images this product should get
        num_images = images_per_product + (1 if product_idx < remainder else 0)
        
        product_images_added = 0
        
        for i in range(num_images):
            if image_index >= len(image_files):
                break
                
            image_file = image_files[image_index]
            image_index += 1
            
            # Check if this image is already linked to this product
            existing = ProductImage.objects.filter(
                product=product,
                image__icontains=image_file.name
            ).exists()
            
            if existing:
                skipped += 1
                continue
            
            # Create ProductImage entry
            try:
                # Image path relative to MEDIA_ROOT
                relative_path = f'products/{image_file.name}'
                
                product_image = ProductImage.objects.create(
                    product=product,
                    image=relative_path,
                    is_primary=(product.images.count() == 0),  # First image is primary
                    alt_text=f"{product.name}"
                )
                
                linked += 1
                product_images_added += 1
                
            except Exception as e:
                print(f"⚠️  Error linking {image_file.name}: {e}")
        
        if product_images_added > 0:
            print(f"✅ {product.name}: Added {product_images_added} images")
    
    print("\n" + "="*70)
    print("📊 LINKING SUMMARY")
    print("="*70)
    print(f"✅ Successfully linked:  {linked}")
    print(f"⏭️  Skipped (existing):  {skipped}")
    print(f"📦 Products updated:    {products.count()}")
    print("="*70 + "\n")
    
    print("🎉 All done!")
    print(f"🌐 You can now view products with images on your website!")
    print()

if __name__ == '__main__':
    try:
        link_images_to_products()
    except Exception as e:
        print(f"\n❌ Error: {e}\n")
        import traceback
        traceback.print_exc()
