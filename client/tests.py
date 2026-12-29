from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from administration.models import Invoice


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
