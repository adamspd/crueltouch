# core/models.py
from django.db import models, transaction
from django_q.tasks import async_task
from django.utils.timezone import now

from core.utils.image_processing import create_thumbnail


class BaseAlbum(models.Model):
    """
    Abstract base for all Album models.
    Provides common fields and behavior.
    """
    album_title = models.CharField(max_length=200)
    creation_date = models.DateTimeField(default=now)

    class Meta:
        abstract = True

    def __str__(self):
        return self.album_title


class BasePhoto(models.Model):
    """
    Abstract base for all Photo models.
    Handles thumbnail generation and WebP conversion automatically.
    """
    file = models.ImageField(upload_to='photos')  # Concrete models override this
    thumbnail = models.ImageField(upload_to='thumbnails', null=True, blank=True)
    date_uploaded = models.DateTimeField(default=now)

    class Meta:
        abstract = True

    def __str__(self):
        album_info = getattr(self, 'album', 'No Album')
        return f"{album_info} ID.{self.id:03d}" if self.id else str(album_info)

    def create_thumbnail_if_needed(self, base_height=300):
        """
        Creates a thumbnail if it doesn't exist.
        Runs in the django-q worker (core.tasks.make_thumbnail), not in the
        upload request.
        """
        if self.file and not self.thumbnail:
            thumbnail_path = create_thumbnail(
                    image_path=self.file.path,
                    base_height=base_height
            )
            if thumbnail_path:
                self.thumbnail = thumbnail_path
                self.save(update_fields=['thumbnail'])

    def save(self, *args, **kwargs):
        is_new = not self.pk
        super().save(*args, **kwargs)

        # New photo: the worker makes its thumbnail once the row is committed.
        # The photo itself is kept as uploaded (no WebP re-encode: a 45 MP
        # photo took about 850 MB and got the web pod killed).
        if is_new and self.file:
            transaction.on_commit(lambda: async_task(
                    'core.tasks.make_thumbnail', self._meta.label, self.pk))

    def _post_save_image_processing(self):
        """
        Runs in the worker for a new photo. Subclasses with a thumbnail
        override it. Default: do nothing.
        """
        pass
