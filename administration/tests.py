import io
import tempfile
import zipfile
from datetime import date, datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from administration.forms import UserChangePasswordForm
from administration.models import PhotoDelivery
from administration.views import get_context
from appointment.models import Appointment, AppointmentRequest, Service


def make_delivery(**kwargs):
    delivery = PhotoDelivery.objects.create(client_name="Test Client", **kwargs)
    return delivery


# The test client uses plain HTTP, which production settings redirect to HTTPS.
@override_settings(SECURE_SSL_REDIRECT=False)
class PhotoDeliveryAvailabilityTests(TestCase):
    def test_is_expired_and_is_available(self):
        today = timezone.now().date()
        active = make_delivery(expiration_date=today + timedelta(days=1))
        self.assertFalse(active.is_expired())
        self.assertTrue(active.is_available())

        expired = make_delivery(expiration_date=today - timedelta(days=1))
        self.assertTrue(expired.is_expired())
        self.assertFalse(expired.is_available())

        inactive = make_delivery(is_active=False, expiration_date=today + timedelta(days=1))
        self.assertFalse(inactive.is_available())

    def test_expired_delivery_returns_410(self):
        delivery = make_delivery(expiration_date=timezone.now().date() - timedelta(days=1))
        response = Client().get(reverse("homepage:get_downloadable_client_images", args=[delivery.id_delivery]))
        self.assertEqual(response.status_code, 410)

    def test_inactive_delivery_returns_404(self):
        delivery = make_delivery(is_active=False)
        response = Client().get(reverse("homepage:get_downloadable_client_images", args=[delivery.id_delivery]))
        self.assertEqual(response.status_code, 404)

    def test_download_zip_expired_returns_410(self):
        delivery = make_delivery(expiration_date=timezone.now().date() - timedelta(days=1))
        response = Client().get(reverse("homepage:download_zip", args=[delivery.id_delivery]))
        self.assertEqual(response.status_code, 410)

    def test_download_zip_inactive_returns_404(self):
        delivery = make_delivery(is_active=False)
        response = Client().get(reverse("homepage:download_zip", args=[delivery.id_delivery]))
        self.assertEqual(response.status_code, 404)


class PhotoDeliveryLinkTests(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        media_override = override_settings(MEDIA_ROOT=media.name)
        media_override.enable()
        self.addCleanup(media_override.disable)

        staff = get_user_model().objects.create_superuser(
            email="owner@example.com", password="Str0ng!Passw0rd", first_name="Owner"
        )
        self.client.force_login(staff)

    def _create_link(self, **headers):
        return self.client.post(
            reverse("administration:create_downloadable_file"),
            {
                "client_name": "Test Client",
                "client_email": "client@example.com",
                "images_client_link": SimpleUploadedFile("photo.jpg", b"photo", content_type="image/jpeg"),
            },
            secure=True,
            headers=headers,
        )

    def test_email_has_full_download_link(self):
        self._create_link()
        delivery = PhotoDelivery.objects.get()
        link = f"https://testserver{delivery.get_absolute_url()}"

        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, ["client@example.com"])
        self.assertIn(link, email.body)
        html = email.alternatives[0][0]
        self.assertIn(f'href="{link}"', html)
        self.assertEqual(self.client.get(link, secure=True).status_code, 200)

    def test_zip_download_contains_the_photos(self):
        self._create_link()
        delivery = PhotoDelivery.objects.get()
        response = self.client.get(reverse("homepage:download_zip", args=[delivery.id_delivery]), secure=True)
        archive = zipfile.ZipFile(io.BytesIO(b"".join(response.streaming_content)))
        self.assertIsNone(archive.testzip())
        self.assertEqual([archive.read(name) for name in archive.namelist()], [b"photo"])

    def test_upload_page_gets_full_download_link(self):
        response = self._create_link(**{"x-requested-with": "XMLHttpRequest"})
        delivery = PhotoDelivery.objects.get()
        self.assertEqual(response.json()["link"], f"https://testserver{delivery.get_absolute_url()}")


class NewClientPasswordTests(TestCase):
    def test_each_new_client_gets_own_password(self):
        staff = get_user_model().objects.create_superuser(
            email="owner@example.com", password="Str0ng!Passw0rd", first_name="Owner"
        )
        self.client.force_login(staff)

        passwords = []
        for email in ("first@example.com", "second@example.com"):
            self.client.post(
                reverse("administration:create_new_client"),
                {"client_name": "Test", "client_email": email},
                secure=True,
            )
            password = mail.outbox[-1].body.split("temporary password is: ")[1].split(" ")[0]
            self.assertTrue(get_user_model().objects.get(email=email).check_password(password))
            passwords.append(password)

        self.assertNotEqual(passwords[0], passwords[1])


class MustChangePasswordAccessTests(TestCase):
    old_password = "Str0ng!Passw0rd"
    new_password = "An0ther!Passw0rd"

    def setUp(self):
        users = get_user_model().objects
        self.owner = users.create_superuser(
            email="owner@example.com", password=self.old_password, first_name="Owner"
        )
        self.user = users.create_user(
            email="client@example.com", password=self.old_password, first_name="Client"
        )
        self.user.set_first_login()
        self.client.force_login(self.user)

    def change_password(self, pk):
        return self.client.post(
            reverse("administration:must_change_password", args=[pk]),
            {"new_password1": self.new_password, "new_password2": self.new_password},
            secure=True,
        )

    def test_other_account_is_refused(self):
        self.assertEqual(self.change_password(self.owner.pk).status_code, 403)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(self.old_password))

    def test_own_account_on_first_login(self):
        self.assertEqual(self.change_password(self.user.pk).status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.new_password))
        self.assertFalse(self.user.first_login)

    def test_own_account_after_first_login_is_refused(self):
        self.user.set_not_first_login()
        self.assertEqual(self.change_password(self.user.pk).status_code, 403)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.old_password))


class AdminSidebarPasswordLinkTests(TestCase):
    def test_link_opens_a_page_the_admin_can_use(self):
        staff = get_user_model().objects.create_superuser(
            email="owner@example.com", password="Str0ng!Passw0rd", first_name="Owner"
        )
        self.client.force_login(staff)
        url = reverse("client:change_password")

        self.assertContains(self.client.get(reverse("administration:help"), secure=True), f'href="{url}"')
        self.assertEqual(self.client.get(url, secure=True).status_code, 200)


class PhotoDeliveryTrackingTests(TestCase):
    def test_record_download_increments(self):
        delivery = make_delivery()
        delivery.record_download()
        delivery.record_download()
        delivery.refresh_from_db()
        self.assertTrue(delivery.was_downloaded)
        self.assertEqual(delivery.download_count, 2)
        self.assertIsNotNone(delivery.last_downloaded_at)

    def test_extend_expiry_from_later_of_current_and_today(self):
        today = timezone.now().date()
        delivery = make_delivery(expiration_date=today + timedelta(days=10))
        delivery.extend_expiry(7)
        delivery.refresh_from_db()
        self.assertEqual(delivery.expiration_date, today + timedelta(days=17))

        expired = make_delivery(expiration_date=today - timedelta(days=3))
        expired.extend_expiry(7)
        expired.refresh_from_db()
        self.assertEqual(expired.expiration_date, today + timedelta(days=7))


class UserChangePasswordFormTests(TestCase):
    def test_mismatched_passwords_rejected(self):
        form = UserChangePasswordForm(data={"new_password1": "Str0ng!Pass", "new_password2": "Different!Pass"})
        self.assertFalse(form.is_valid())
        self.assertIn("new_password2", form.errors)

    def test_weak_password_rejected(self):
        form = UserChangePasswordForm(data={"new_password1": "12345678", "new_password2": "12345678"})
        self.assertFalse(form.is_valid())
        self.assertIn("new_password1", form.errors)

    def test_strong_password_accepted(self):
        form = UserChangePasswordForm(data={"new_password1": "Str0ng!Passw0rd", "new_password2": "Str0ng!Passw0rd"})
        self.assertTrue(form.is_valid(), form.errors)


class MonthOverMonthTests(TestCase):
    def setUp(self):
        self.service = Service.objects.create(
            name="Session", duration=timedelta(hours=1), price="100.00"
        )
        self.user = get_user_model().objects.create_user(
            email="admin@example.com", password="Str0ng!Passw0rd", first_name="Admin"
        )

    def _request(self):
        request = RequestFactory().get("/")
        request.user = self.user
        return request

    def _make_appointment(self, created_at):
        # bulk_create bypasses AppointmentRequest.save()'s "date cannot be in the past" check
        request = AppointmentRequest.objects.bulk_create([
            AppointmentRequest(date=created_at.date(), start_time=time(10, 0), end_time=time(11, 0), service=self.service)
        ])[0]
        appointment = Appointment.objects.bulk_create([Appointment(appointment_request=request)])[0]
        Appointment.objects.filter(pk=appointment.pk).update(created_at=created_at)
        return appointment

    def test_percentage_uses_year_aware_ranges(self):
        now = timezone.now()
        this_month = now.replace(day=15, hour=12, minute=0, second=0, microsecond=0)
        last_month = (this_month - timedelta(days=45)).replace(day=15)
        self._make_appointment(this_month)
        self._make_appointment(this_month)
        self._make_appointment(last_month)

        request = self._request()
        context = get_context(request)
        self.assertEqual(context["increase_percentage"], 100.0)

    def test_no_appointments_gives_zero(self):
        request = self._request()
        context = get_context(request)
        self.assertEqual(context["increase_percentage"], 0)
