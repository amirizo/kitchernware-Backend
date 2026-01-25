#!/usr/bin/env python
"""
Script to upload product images from flash drive to production
Supports both local development and remote production servers
"""
import os
import sys
import django
import requests
from pathlib import Path
from PIL import Image
import io

# Setup Django environment
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'kitchenware.settings.production')
django.setup()

from apps.products.models import Product, ProductImage
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile

User = get_user_model()

# Configuration
FLASH_DRIVE_PATH = "/media/cybergang/1234-5678/ONE FOR ALL PICS"
IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.gif', '.webp'}


def optimize_image(image_path, max_size=(1920, 1920), quality=85):
    """Optimize image size for web"""
    try:
        with Image.open(image_path) as img:
            # Convert RGBA to RGB if necessary
            if img.mode in ('RGBA', 'LA', 'P'):
                background = Image.new('RGB', img.size, (255, 255, 255))
                if img.mode == 'P':
                    img = img.convert('RGBA')
                background.paste(img, mask=img.split()[-1] if img.mode == 'RGBA' else None)
                img = background
            
            # Resize if larger than max_size
            img.thumbnail(max_size, Image.Resampling.LANCZOS)
            
            # Save to bytes
            output = io.BytesIO()
            img.save(output, format='JPEG', quality=quality, optimize=True)
            output.seek(0)
            return output
    except Exception as e:
        print(f"Error optimizing {image_path}: {e}")
        return None


def get_image_files():
    """Get all image files from flash drive"""
    image_files = []
    flash_path = Path(FLASH_DRIVE_PATH)
    
    if not flash_path.exists():
        print(f"❌ Flash drive path not found: {FLASH_DRIVE_PATH}")
        print("Please check if your flash drive is mounted.")
        return []
    
    for file_path in flash_path.rglob('*'):
        if file_path.is_file() and file_path.suffix.lower() in IMAGE_EXTENSIONS:
            image_files.append(file_path)
    
    return sorted(image_files)


def upload_to_local_media():
    """Method 1: Copy images directly to local media folder (for local/production on same server)"""
    print("\n" + "="*70)
    print("📁 METHOD 1: Copying images to local media folder")
    print("="*70 + "\n")
    
    image_files = get_image_files()
    
    if not image_files:
        print("❌ No images found on flash drive!")
        return
    
    print(f"✅ Found {len(image_files)} images to upload\n")
    
    # Get all products
    products = Product.objects.all()
    
    if not products.exists():
        print("⚠️  No products found in database. Please create products first.")
        return
    
    print(f"📦 Found {products.count()} products in database\n")
    
    uploaded_count = 0
    skipped_count = 0
    error_count = 0
    
    for idx, image_file in enumerate(image_files, 1):
        try:
            # Try to match image to product by filename
            filename = image_file.stem  # e.g., "IMG_0443" or "12"
            
            # Get or create product (you can modify matching logic)
            # For now, we'll cycle through products
            product = products[(idx - 1) % products.count()]
            
            # Check if product already has this image
            existing_image = ProductImage.objects.filter(
                product=product,
                image__icontains=image_file.name
            ).first()
            
            if existing_image:
                print(f"⏭️  [{idx}/{len(image_files)}] Skipped: {image_file.name} (already exists)")
                skipped_count += 1
                continue
            
            # Optimize image
            optimized = optimize_image(image_file)
            if not optimized:
                print(f"⚠️  [{idx}/{len(image_files)}] Error optimizing: {image_file.name}")
                error_count += 1
                continue
            
            # Create Django file
            django_file = SimpleUploadedFile(
                name=image_file.name.lower(),
                content=optimized.read(),
                content_type='image/jpeg'
            )
            
            # Create ProductImage
            product_image = ProductImage.objects.create(
                product=product,
                image=django_file,
                is_primary=(product.images.count() == 0),  # First image is primary
                alt_text=f"{product.name} - {image_file.stem}"
            )
            
            print(f"✅ [{idx}/{len(image_files)}] Uploaded: {image_file.name} → {product.name}")
            uploaded_count += 1
            
        except Exception as e:
            print(f"❌ [{idx}/{len(image_files)}] Error: {image_file.name} - {str(e)}")
            error_count += 1
    
    print("\n" + "="*70)
    print("📊 UPLOAD SUMMARY")
    print("="*70)
    print(f"✅ Successfully uploaded: {uploaded_count}")
    print(f"⏭️  Skipped (duplicates):  {skipped_count}")
    print(f"❌ Errors:               {error_count}")
    print(f"📁 Total processed:      {len(image_files)}")
    print("="*70 + "\n")


def upload_via_api(api_url, token):
    """Method 2: Upload images via REST API (for remote production server)"""
    print("\n" + "="*70)
    print("🌐 METHOD 2: Uploading images via REST API")
    print("="*70 + "\n")
    
    image_files = get_image_files()
    
    if not image_files:
        print("❌ No images found on flash drive!")
        return
    
    print(f"✅ Found {len(image_files)} images to upload\n")
    
    headers = {
        'Authorization': f'Bearer {token}'
    }
    
    # Get all products via API
    try:
        response = requests.get(f"{api_url}/api/products/", headers=headers)
        response.raise_for_status()
        products = response.json().get('results', [])
        print(f"📦 Found {len(products)} products in database\n")
    except Exception as e:
        print(f"❌ Error fetching products: {e}")
        return
    
    if not products:
        print("⚠️  No products found in database. Please create products first.")
        return
    
    uploaded_count = 0
    skipped_count = 0
    error_count = 0
    
    for idx, image_file in enumerate(image_files, 1):
        try:
            # Get product (cycling through)
            product = products[(idx - 1) % len(products)]
            
            # Optimize image
            optimized = optimize_image(image_file)
            if not optimized:
                print(f"⚠️  [{idx}/{len(image_files)}] Error optimizing: {image_file.name}")
                error_count += 1
                continue
            
            # Prepare multipart upload
            files = {
                'image': (image_file.name.lower(), optimized, 'image/jpeg')
            }
            data = {
                'product': product['id'],
                'is_primary': product.get('images', []) == [],
                'alt_text': f"{product['name']} - {image_file.stem}"
            }
            
            # Upload via API (adjust endpoint as needed)
            response = requests.post(
                f"{api_url}/api/products/{product['id']}/images/",
                headers=headers,
                files=files,
                data=data
            )
            
            if response.status_code in [200, 201]:
                print(f"✅ [{idx}/{len(image_files)}] Uploaded: {image_file.name} → {product['name']}")
                uploaded_count += 1
            else:
                print(f"⚠️  [{idx}/{len(image_files)}] API Error: {response.status_code} - {image_file.name}")
                error_count += 1
                
        except Exception as e:
            print(f"❌ [{idx}/{len(image_files)}] Error: {image_file.name} - {str(e)}")
            error_count += 1
    
    print("\n" + "="*70)
    print("📊 UPLOAD SUMMARY")
    print("="*70)
    print(f"✅ Successfully uploaded: {uploaded_count}")
    print(f"⏭️  Skipped (duplicates):  {skipped_count}")
    print(f"❌ Errors:               {error_count}")
    print(f"📁 Total processed:      {len(image_files)}")
    print("="*70 + "\n")


def bulk_copy_to_media():
    """Method 3: Bulk copy to media folder without database entries"""
    print("\n" + "="*70)
    print("📋 METHOD 3: Bulk copying images to media/products folder")
    print("="*70 + "\n")
    
    import shutil
    
    image_files = get_image_files()
    
    if not image_files:
        print("❌ No images found on flash drive!")
        return
    
    # Create media/products directory if it doesn't exist
    media_products_dir = Path(__file__).parent / 'media' / 'products'
    media_products_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"📁 Target directory: {media_products_dir}")
    print(f"✅ Found {len(image_files)} images to copy\n")
    
    copied = 0
    skipped = 0
    
    for idx, image_file in enumerate(image_files, 1):
        dest = media_products_dir / image_file.name.lower()
        
        if dest.exists():
            print(f"⏭️  [{idx}/{len(image_files)}] Skipped: {image_file.name} (exists)")
            skipped += 1
        else:
            try:
                shutil.copy2(image_file, dest)
                print(f"✅ [{idx}/{len(image_files)}] Copied: {image_file.name}")
                copied += 1
            except Exception as e:
                print(f"❌ [{idx}/{len(image_files)}] Error: {image_file.name} - {e}")
    
    print(f"\n✅ Copied {copied} images, skipped {skipped}\n")


def main():
    print("\n" + "🖼️  " + "="*68)
    print("   KITCHENWARE PRODUCT IMAGE UPLOADER")
    print("="*70 + "\n")
    
    print("Select upload method:\n")
    print("1. Upload to LOCAL database (recommended for production on same server)")
    print("2. Upload via REST API (for remote production server)")
    print("3. Bulk copy to media folder (manual database entry later)")
    print("4. Show image statistics only")
    print("0. Exit\n")
    
    choice = input("Enter your choice (0-4): ").strip()
    
    if choice == '1':
        confirm = input("\n⚠️  This will upload images to your database. Continue? (yes/no): ")
        if confirm.lower() in ['yes', 'y']:
            upload_to_local_media()
    
    elif choice == '2':
        api_url = input("\nEnter API URL (e.g., https://api.mpendaemall.com): ").strip()
        token = input("Enter your JWT token: ").strip()
        
        if api_url and token:
            confirm = input("\n⚠️  This will upload images via API. Continue? (yes/no): ")
            if confirm.lower() in ['yes', 'y']:
                upload_via_api(api_url, token)
    
    elif choice == '3':
        confirm = input("\n⚠️  This will copy images to media folder. Continue? (yes/no): ")
        if confirm.lower() in ['yes', 'y']:
            bulk_copy_to_media()
    
    elif choice == '4':
        image_files = get_image_files()
        print(f"\n📊 Statistics:")
        print(f"   Total images: {len(image_files)}")
        print(f"   Location: {FLASH_DRIVE_PATH}")
        
        if image_files:
            total_size = sum(f.stat().st_size for f in image_files)
            print(f"   Total size: {total_size / (1024*1024):.2f} MB")
            print(f"\n   First 10 images:")
            for img in image_files[:10]:
                print(f"   - {img.name}")
    
    elif choice == '0':
        print("\n👋 Goodbye!\n")
    
    else:
        print("\n❌ Invalid choice!\n")


if __name__ == '__main__':
    main()
