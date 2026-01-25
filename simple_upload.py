#!/usr/bin/env python3
"""
Simple Product Image Upload Script
Copies images from flash drive to media/products folder
"""
import os
import shutil
from pathlib import Path
from PIL import Image
import io

# Configuration
FLASH_DRIVE_PATH = "/media/cybergang/1234-5678/ONE FOR ALL PICS"
MEDIA_PRODUCTS_DIR = Path(__file__).parent / 'media' / 'products'
IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.gif', '.webp'}
MAX_SIZE = (1920, 1920)
QUALITY = 85

def optimize_image(source_path, dest_path):
    """Optimize image size and quality"""
    try:
        with Image.open(source_path) as img:
            # Convert RGBA to RGB if necessary
            if img.mode in ('RGBA', 'LA', 'P'):
                background = Image.new('RGB', img.size, (255, 255, 255))
                if img.mode == 'P':
                    img = img.convert('RGBA')
                if img.mode in ('RGBA', 'LA'):
                    background.paste(img, mask=img.split()[-1])
                    img = background
                else:
                    img = img.convert('RGB')
            elif img.mode != 'RGB':
                img = img.convert('RGB')
            
            # Resize if larger than max_size
            img.thumbnail(MAX_SIZE, Image.Resampling.LANCZOS)
            
            # Save optimized image
            img.save(dest_path, format='JPEG', quality=QUALITY, optimize=True)
            return True
    except Exception as e:
        print(f"   ⚠️  Error optimizing: {e}")
        # If optimization fails, just copy the original
        try:
            shutil.copy2(source_path, dest_path)
            return True
        except:
            return False

def get_image_files():
    """Get all image files from flash drive"""
    image_files = []
    flash_path = Path(FLASH_DRIVE_PATH)
    
    if not flash_path.exists():
        print(f"❌ Flash drive path not found: {FLASH_DRIVE_PATH}")
        return []
    
    for file_path in flash_path.rglob('*'):
        if file_path.is_file() and file_path.suffix.lower() in IMAGE_EXTENSIONS:
            image_files.append(file_path)
    
    return sorted(image_files)

def main():
    print("\n" + "="*70)
    print("🖼️  KITCHENWARE PRODUCT IMAGE UPLOADER (Simple Mode)")
    print("="*70 + "\n")
    
    # Check flash drive
    image_files = get_image_files()
    
    if not image_files:
        print("❌ No images found on flash drive!")
        print(f"   Expected location: {FLASH_DRIVE_PATH}")
        return
    
    print(f"✅ Found {len(image_files)} images on flash drive")
    
    # Create media directory
    MEDIA_PRODUCTS_DIR.mkdir(parents=True, exist_ok=True)
    print(f"📁 Target directory: {MEDIA_PRODUCTS_DIR}")
    print()
    
    # Calculate total size
    total_size = sum(f.stat().st_size for f in image_files) / (1024 * 1024)
    print(f"📊 Total size: {total_size:.2f} MB")
    print()
    
    confirm = input("⚠️  Ready to upload images? This will optimize and copy them. (yes/no): ")
    
    if confirm.lower() not in ['yes', 'y']:
        print("\n❌ Upload cancelled.\n")
        return
    
    print("\n" + "="*70)
    print("🚀 Starting upload...")
    print("="*70 + "\n")
    
    uploaded = 0
    skipped = 0
    errors = 0
    
    for idx, image_file in enumerate(image_files, 1):
        # Create destination filename (lowercase)
        dest_filename = image_file.name.lower()
        # Remove .aae files
        if dest_filename.endswith('.aae'):
            continue
            
        dest_path = MEDIA_PRODUCTS_DIR / dest_filename
        
        # Check if already exists
        if dest_path.exists():
            print(f"⏭️  [{idx}/{len(image_files)}] Skipped: {image_file.name} (already exists)")
            skipped += 1
            continue
        
        # Optimize and copy
        print(f"📤 [{idx}/{len(image_files)}] Processing: {image_file.name}...", end=' ')
        
        if optimize_image(image_file, dest_path):
            # Check size reduction
            original_size = image_file.stat().st_size / 1024
            new_size = dest_path.stat().st_size / 1024
            reduction = ((original_size - new_size) / original_size * 100) if original_size > 0 else 0
            
            print(f"✅ ({original_size:.0f}KB → {new_size:.0f}KB, -{reduction:.0f}%)")
            uploaded += 1
        else:
            print(f"❌ Failed")
            errors += 1
    
    print("\n" + "="*70)
    print("📊 UPLOAD SUMMARY")
    print("="*70)
    print(f"✅ Successfully uploaded: {uploaded}")
    print(f"⏭️  Skipped (duplicates):  {skipped}")
    print(f"❌ Errors:               {errors}")
    print(f"📁 Total processed:      {len(image_files)}")
    print("="*70 + "\n")
    
    if uploaded > 0:
        print("🎉 Upload complete!")
        print(f"📂 Images are now in: {MEDIA_PRODUCTS_DIR}")
        print()
        print("📝 NEXT STEPS:")
        print("   1. Images are now in your media/products folder")
        print("   2. You need to link them to products in the database")
        print("   3. Options to do this:")
        print("      a) Via Django Admin: https://api.mpendaemall.com/admin/")
        print("      b) Run: python manage.py shell")
        print("      c) Use the full upload_product_images.py script")
        print()

if __name__ == '__main__':
    main()
