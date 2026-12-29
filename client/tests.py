import re
from io import StringIO

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from administration.models import Invoice
from client.models import Album, Photo


def make_user(email):
    return get_user_model().objects.create_user(email=email, password="Str0ng!Passw0rd", first_name="Test")


# The test client uses plain HTTP, which production settings redirect to HTTPS.
@override_settings(SECURE_SSL_REDIRECT=False)
class ClientInvoicePortalTests(TestCase):
    def setUp(self):
        self.user = make_user("owner@example.com")
        self.other = make_user("other@example.com")
        self.invoice = Invoice.objects.create(client=self.user, invoice_number="INV-TEST-1")
        self.other_invoice = Invoice.objects.create(client=self.other, invoice_number="INV-TEST-2")

    def test_invoice_list_shows_only_own(self):
        client = Client()
        client.force_login(self.user)
        response = client.get(reverse("client:invoice_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "INV-TEST-1")
        self.assertNotContains(response, "INV-TEST-2")

    def test_invoice_detail_other_client_404(self):
        client = Client()
        client.force_login(self.user)
        response = client.get(reverse("client:invoice_detail", args=["INV-TEST-2"]))
        self.assertEqual(response.status_code, 404)

    def test_invoice_pdf_other_client_404(self):
        client = Client()
        client.force_login(self.user)
        response = client.get(reverse("client:invoice_pdf", args=["INV-TEST-2"]))
        self.assertEqual(response.status_code, 404)

    def test_invoice_list_requires_login(self):
        response = Client().get(reverse("client:invoice_list"))
        self.assertEqual(response.status_code, 302)


@override_settings(SECURE_SSL_REDIRECT=False)
class RequiredPasswordResetTests(TestCase):
    OLD = "Sh4red!Passw0rd"
    NEW = "An0ther!Passw0rd"

    def setUp(self):
        self.user = get_user_model().objects.create_user(email="old@example.com", password=self.OLD, first_name="Old")
        self.user.set_first_login()
        self.other = make_user("done@example.com")

    def _login(self, password):
        return self.client.post(reverse("client:login"), {"email": "old@example.com", "password": password})

    def test_dry_run_changes_nothing(self):
        call_command("require_password_reset", stdout=StringIO())
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.OLD))

    def test_old_password_emails_link_that_sets_a_new_one(self):
        call_command("require_password_reset", "--apply", stdout=StringIO())
        self.other.refresh_from_db()
        self.assertTrue(self.other.has_usable_password())

        self._login(self.OLD)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(mail.outbox[-1].to, ["old@example.com"])
        link = re.search(r"http://testserver(/reset/\S+)", mail.outbox[-1].body).group(1)

        form_url = self.client.get(link).url
        self.client.post(form_url, {"new_password1": self.NEW, "new_password2": self.NEW})
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.NEW))
        self.assertFalse(self.user.first_login)

        self._login(self.NEW)
        self.assertIn("_auth_user_id", self.client.session)


@override_settings(SECURE_SSL_REDIRECT=False, ADMINS=["studio@example.com"],
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class FinishSelectionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user("chooser@example.com")
        self.album = Album.objects.create(owner=self.user)
        self.url = reverse("client:finish_selection", args=[self.album.pk])
        self.client.force_login(self.user)

    def _like_one(self):
        photo = Photo.objects.create(is_favorite=True)
        self.album.photos.add(photo)

    def test_emails_owner_once(self):
        self._like_one()
        self.client.post(self.url)
        self.client.post(self.url)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("selected 1 photo(s)", mail.outbox[0].body)

    def test_nothing_selected_sends_nothing(self):
        self.client.post(self.url)
        self.assertEqual(len(mail.outbox), 0)

    def test_other_client_cannot_send(self):
        self._like_one()
        self.client.force_login(make_user("other@example.com"))
        self.assertEqual(self.client.post(self.url).status_code, 404)
        self.assertEqual(len(mail.outbox), 0)
