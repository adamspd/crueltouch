from datetime import timedelta

from appointment.models import Service
from django.test import TestCase, override_settings
from django.urls import reverse

from homepage.models import City, ServiceCityAvailability


@override_settings(SECURE_SSL_REDIRECT=False)
class ServicesDefaultCityTests(TestCase):
    def setUp(self):
        self.first = City.objects.create(name="Naples", display_order=1)
        second = City.objects.create(name="Tampa", display_order=2)
        service = Service.objects.create(name="Portrait", duration=timedelta(hours=1), price="150.00",
                                         image="services/test.webp")
        ServiceCityAvailability.objects.create(service=service, city=self.first)
        ServiceCityAvailability.objects.create(service=service, city=second, custom_price="250.00")
        self.url = reverse("homepage:services_offered")

    def test_packages_show_without_picking_a_city(self):
        for query in ("", "?city=999", "?city=abc"):
            response = self.client.get(self.url + query)
            self.assertEqual(response.context["selected_city"], self.first)
            self.assertEqual([s.displayed_price for s in response.context["portrait_service"]], [150])
            self.assertContains(response, "Prices shown for Naples")

    def test_picked_city_keeps_its_price(self):
        tampa = City.objects.get(name="Tampa")
        response = self.client.get(f"{self.url}?city={tampa.pk}")
        self.assertEqual([s.displayed_price for s in response.context["portrait_service"]], [250])
        self.assertNotContains(response, "Prices shown for")
