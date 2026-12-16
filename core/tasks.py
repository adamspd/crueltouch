# core/tasks.py
from django.apps import apps


def make_thumbnail(model_label, photo_id):
    """
    Django Q task: image processing for a newly uploaded photo, in the worker.
    The photo may have been deleted before the task ran: then do nothing.
    """
    photo = apps.get_model(model_label).objects.filter(pk=photo_id).first()
    if photo:
        photo._post_save_image_processing()
