# utils/image_processing.py
"""
Centralized image processing utilities.
Handles thumbnail generation for all photo models.
"""
import os
from PIL import Image, ImageOps
from django.core.files.storage import default_storage


def create_thumbnail(image_path, base_height=300):
    """
    Creates a thumbnail from an image file.

    Args:
        image_path: Path to the source image
        base_height: Target height for thumbnail (maintains aspect ratio)

    Returns:
        Path to the created thumbnail, or None if failed
    """
    if not os.path.exists(image_path):
        return None

    try:
        with Image.open(image_path) as img:
            # JPEG: decode at a smaller scale right away. A full-size photo
            # decoded whole takes hundreds of MB and got the web pod killed.
            img.draft('RGB', (base_height * 4, base_height))
            img = ImageOps.exif_transpose(img)
            img.thumbnail((base_height * 10, base_height), Image.Resampling.LANCZOS)

            # Convert RGBA to RGB if necessary
            if img.mode == 'RGBA':
                img = img.convert('RGB')

            # Generate thumbnail filename
            base_name = os.path.basename(image_path)
            name, ext = os.path.splitext(base_name)
            thumbnail_name = f'{name}_thumbnail.webp'

            # Determine thumbnail directory
            dir_path = os.path.dirname(image_path)
            thumbnail_dir = os.path.join(dir_path, 'thumbnails')
            os.makedirs(thumbnail_dir, exist_ok=True)

            thumbnail_path = os.path.join(thumbnail_dir, thumbnail_name)

            # Save as WebP
            img.save(thumbnail_path, format='WEBP', quality=85, optimize=True)

            # Return relative path from media root
            media_root = default_storage.location
            return os.path.relpath(thumbnail_path, media_root)

    except Exception as e:
        print(f"Error creating thumbnail: {e}")
        return None

