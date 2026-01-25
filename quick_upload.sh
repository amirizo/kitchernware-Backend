#!/bin/bash
# Quick Upload Script for Product Images
# This script activates the virtual environment and runs the upload tool

echo "🖼️  KitchenWare Product Image Upload Tool"
echo "=========================================="
echo ""

# Check if flash drive is mounted
if [ ! -d "/media/cybergang/1234-5678/ONE FOR ALL PICS" ]; then
    echo "❌ Error: Flash drive not found!"
    echo "   Expected location: /media/cybergang/1234-5678/ONE FOR ALL PICS"
    echo ""
    echo "   Please ensure your flash drive is connected and mounted."
    echo "   You can check with: lsblk"
    exit 1
fi

# Count images
IMAGE_COUNT=$(find "/media/cybergang/1234-5678/ONE FOR ALL PICS" -type f \( -iname "*.jpg" -o -iname "*.jpeg" -o -iname "*.png" \) | wc -l)
echo "✅ Found $IMAGE_COUNT images on flash drive"
echo ""

# Activate virtual environment and run script
cd /home/cybergang/Desktop/kitchernware-Backend
source venv/bin/activate
python upload_product_images.py
