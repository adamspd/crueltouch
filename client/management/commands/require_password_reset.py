from django.core.management.base import BaseCommand

from client.models import UserClient


class Command(BaseCommand):
    help = ("Disable the password of clients who never changed their temporary one. "
            "Their next login attempt emails them a reset link. Dry run unless --apply is given.")

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help="Make the change.")

    def handle(self, *args, **options):
        users = [u for u in UserClient.objects.filter(first_login=True, is_staff=False, is_superuser=False)
                 if u.has_usable_password()]
        if not options['apply']:
            self.stdout.write(f"{len(users)} account(s) would have to reset their password. "
                              "Nothing changed: run again with --apply.")
            return
        for user in users:
            user.set_unusable_password()
            user.save(update_fields=['password'])
        self.stdout.write(f"{len(users)} account(s) must now reset their password.")
