# 🖼️ Product Image Upload Guide

This guide explains how to upload the 397 product images from your flash drive to production.

## 📋 Overview

- **Total Images**: 397 images (543 MB)
- **Location**: `/media/cybergang/1234-5678/ONE FOR ALL PICS`
- **Target**: Production server at `api.mpendaemall.com`

---

## 🚀 Method 1: Automated Upload Script (RECOMMENDED)

### Step 1: Run the Upload Script

```bash
# Make sure you're in the project directory
cd /home/cybergang/Desktop/kitchernware-Backend

# Activate your virtual environment (if using one)
source venv/bin/activate  # or whatever your venv is called

# Run the upload script
python upload_product_images.py
```

### Step 2: Choose Upload Method

The script offers 4 options:

1. **Upload to LOCAL database** - Best if production is on this server
2. **Upload via REST API** - Best if production is on remote server
3. **Bulk copy to media folder** - Fast copy, manual DB entry later
4. **Show statistics only** - Preview without uploading

### Features:
- ✅ Automatic image optimization (resize, compress)
- ✅ Duplicate detection
- ✅ Progress tracking
- ✅ Error handling
- ✅ Upload summary report

---

## 🌐 Method 2: Upload via Django Admin Panel

### Step 1: Access Admin Panel

```
https://api.mpendaemall.com/admin/
```

### Step 2: Navigate to Products

1. Login with admin credentials
2. Go to **Products** → **Product Images**
3. Click **Add Product Image**
4. Select product, upload image, set as primary if needed

### Pros:
- User-friendly interface
- Visual confirmation
- No technical skills needed

### Cons:
- Manual process for 397 images (time-consuming)
- No bulk upload in default admin

---

## 📡 Method 3: Upload via REST API (Manual)

### Step 1: Get Authentication Token

```bash
curl -X POST https://api.mpendaemall.com/api/auth/login/ \
  -H "Content-Type: application/json" \
  -d '{
    "email": "your-admin@email.com",
    "password": "your-password"
  }'
```

Save the `access` token from response.

### Step 2: Upload Images

```bash
# Upload single image
curl -X POST https://api.mpendaemall.com/api/products/1/images/ \
  -H "Authorization: Bearer YOUR_TOKEN_HERE" \
  -F "image=@/media/cybergang/1234-5678/ONE FOR ALL PICS/IMG_0443.JPG" \
  -F "is_primary=true" \
  -F "alt_text=Product Image"
```

### Step 3: Automate with Bash Script

```bash
#!/bin/bash
TOKEN="your_jwt_token_here"
API_URL="https://api.mpendaemall.com"

# Loop through all images
for img in "/media/cybergang/1234-5678/ONE FOR ALL PICS"/*.{jpg,JPG,jpeg,png}; do
  if [ -f "$img" ]; then
    curl -X POST "$API_URL/api/products/1/images/" \
      -H "Authorization: Bearer $TOKEN" \
      -F "image=@$img" \
      -F "alt_text=$(basename "$img")"
    echo "Uploaded: $(basename "$img")"
  fi
done
```

---

## 🔧 Method 4: Direct File Copy + Database Import

### Step 1: Copy Images to Production Media Folder

```bash
# If production is on the same server
cp -r "/media/cybergang/1234-5678/ONE FOR ALL PICS/"*.JPG \
  /home/cybergang/Desktop/kitchernware-Backend/media/products/

# If production is on remote server (via SSH)
scp "/media/cybergang/1234-5678/ONE FOR ALL PICS/"*.JPG \
  user@api.mpendaemall.com:/path/to/backend/media/products/
```

### Step 2: Create Database Entries

Run Django shell:

```bash
python manage.py shell
```

Then execute:

```python
from apps.products.models import Product, ProductImage
from pathlib import Path

# Get all products
products = Product.objects.all()

# Get all image files
media_path = Path('media/products/')
image_files = list(media_path.glob('*.jpg')) + list(media_path.glob('*.JPG'))

print(f"Found {len(image_files)} images")
print(f"Found {products.count()} products")

# Create ProductImage entries
for idx, image_file in enumerate(image_files):
    # Match to product (modify logic as needed)
    product = products[idx % products.count()]
    
    # Create database entry
    ProductImage.objects.create(
        product=product,
        image=f'products/{image_file.name}',
        is_primary=(product.images.count() == 0),
        alt_text=f"{product.name} - {image_file.stem}"
    )
    print(f"Created entry for: {image_file.name}")

print("Done!")
```

---

## 🎯 Method 5: Using Management Command

### Create Custom Management Command

Create file: `apps/products/management/commands/import_images.py`

```python
from django.core.management.base import BaseCommand
from apps.products.models import Product, ProductImage
from pathlib import Path

class Command(BaseCommand):
    help = 'Import product images from flash drive'

    def add_arguments(self, parser):
        parser.add_argument('--path', type=str, help='Path to images folder')

    def handle(self, *args, **options):
        path = options.get('path') or '/media/cybergang/1234-5678/ONE FOR ALL PICS'
        # Import logic here
        self.stdout.write(self.style.SUCCESS(f'Imported images from {path}'))
```

### Run Command:

```bash
python manage.py import_images --path "/media/cybergang/1234-5678/ONE FOR ALL PICS"
```

---

## 📊 Pre-Upload Checklist

- [ ] Flash drive is mounted and accessible
- [ ] 397 images are present in folder
- [ ] Products exist in database
- [ ] Media folder has write permissions
- [ ] Sufficient disk space (need ~600MB including processed images)
- [ ] Database backup created (recommended)

### Check Products Count:

```bash
python manage.py shell -c "from apps.products.models import Product; print(f'Products: {Product.objects.count()}')"
```

---

## 🔍 Troubleshooting

### Issue: "Flash drive not found"
```bash
# Check if mounted
lsblk
mount | grep media

# Remount if needed
udisksctl mount -b /dev/sdb1
```

### Issue: "Permission denied"
```bash
# Fix media folder permissions
sudo chown -R $USER:$USER media/
chmod -R 755 media/
```

### Issue: "Product not found"
- Create products first before uploading images
- Or use Method 3 to copy files first

### Issue: "Database locked" (SQLite)
```bash
# Close any other processes using the database
# Check with:
lsof db.sqlite3
```

---

## 📈 Post-Upload Verification

### Check Upload Success:

```bash
# Count images in media folder
find media/products -type f | wc -l

# Check database entries
python manage.py shell -c "from apps.products.models import ProductImage; print(f'Images in DB: {ProductImage.objects.count()}')"

# Check via API
curl https://api.mpendaemall.com/api/products/ | jq '.results[].images'
```

---

## 💡 Best Practices

1. **Backup First**: Always backup database before bulk operations
2. **Test Small**: Upload 5-10 images first to verify
3. **Name Convention**: Use descriptive filenames matching product SKUs
4. **Optimize Images**: Compress images to reduce storage (script does this automatically)
5. **Primary Image**: Ensure each product has one primary image set
6. **Alt Text**: Add descriptive alt text for SEO and accessibility

---

## 🎬 Quick Start (Fastest Method)

```bash
# 1. Navigate to project
cd /home/cybergang/Desktop/kitchernware-Backend

# 2. Make script executable
chmod +x upload_product_images.py

# 3. Run script
python upload_product_images.py

# 4. Choose option 1 (local upload)

# 5. Type 'yes' to confirm

# 6. Wait for completion (may take 5-10 minutes)
```

---

## 📞 Need Help?

If you encounter issues:

1. Check the error message in terminal
2. Verify flash drive is mounted: `ls -la /media/cybergang/1234-5678/`
3. Ensure products exist: `python manage.py shell -c "from apps.products.models import Product; print(Product.objects.count())"`
4. Check logs: `tail -f logs/django.log` (if logging is configured)

---

**Good luck with your image upload! 🚀**
