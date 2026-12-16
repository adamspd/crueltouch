# portfolio/models.py
from django.db import models
from core.models import BaseAlbum, BasePhoto


class Album(BaseAlbum):
    """
    Portfolio albums - unlimited, for gallery display.
    """
    pass


class Photo(BasePhoto):
    album = models.ForeignKey(Album, on_delete=models.CASCADE)
    file = models.ImageField(upload_to='Portfolio', null=True, blank=True)
    thumbnail = models.ImageField(upload_to='Portfolio/thumbnails', null=True, blank=True)

    def _post_save_image_processing(self):
        """Create a thumbnail, then convert to WebP, on upload.
        Thumbnail first: from the JPEG it can decode at a small scale."""
        self.create_thumbnail_if_needed(base_height=500)
        self.convert_to_webp_if_needed(media_subfolder='Portfolio')
