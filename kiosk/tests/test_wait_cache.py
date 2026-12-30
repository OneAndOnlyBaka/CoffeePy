import time
from decimal import Decimal

from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from coffee import privacy
from coffee.models import CoffeeSort, Member, NfcReaderStatus, NfcScan
from kiosk import views


@override_settings(KIOSK_WAIT_CACHE_SECONDS=2)
class WaitCacheTestCase(TestCase):
    """The wait screen is rendered once and handed out for KIOSK_WAIT_CACHE_SECONDS - what the device does;
    the other tests run without it."""

    def setUp(self):
        views._wait_rendered.clear()
        self.addCleanup(views._wait_rendered.clear)
        self.client = Client()
        CoffeeSort.objects.create(name="espresso", price=Decimal("0.30"), machine_strokes=1)
        NfcReaderStatus.objects.create(pk=1, is_online=True)
        self.client.get(reverse("kiosk:index"))

    def poll(self):
        return self.client.get(reverse("kiosk:panel"))

    def expire(self):
        for key, (at, html) in list(views._wait_rendered.items()):
            views._wait_rendered[key] = (at - 2, html)

    def test_the_next_polls_get_the_same_screen_for_three_queries(self):
        first = self.poll()
        with CaptureQueriesContext(connection) as queries:
            second = self.poll()
        self.assertEqual(first.content, second.content)
        self.assertEqual(second["Content-Type"], first["Content-Type"])
        # the session, the line for the machine, a new card - nothing else is asked
        self.assertLessEqual(len(queries), 3, [q["sql"] for q in queries])

    def test_what_changes_around_it_shows_once_the_time_is_over(self):
        self.poll()
        NfcReaderStatus.objects.update(is_online=False)
        self.assertNotContains(self.poll(), "Card reader not available")
        self.expire()
        self.assertContains(self.poll(), "Card reader not available")

    def test_a_card_tap_is_not_held_back(self):
        Member.objects.create(uid=0xDDCCBBAA, nickname="Alice X.", privacy_version=privacy.VERSION)
        self.poll()
        NfcScan.objects.create(uid="AABBCCDD", event=NfcScan.EVENT_INSERTED)
        response = self.poll()
        self.assertContains(response, "Alice X.")
        self.assertNotContains(response, "Apply your card")
        self.assertContains(self.poll(), "Alice X.")  # and a logged-in screen is never the kept one

    def test_each_mode_keeps_its_own(self):
        order = self.poll()
        self.client.get(reverse("kiosk:nav", args=["info"]))
        info = self.poll()
        self.assertNotEqual(order.content, info.content)
        self.assertEqual(self.poll().content, info.content)

    def test_a_thank_you_is_shown_and_not_the_kept_screen(self):
        self.poll()
        session = self.client.session
        session["thank_you_until"] = time.time() + 30
        session["thank_you_message"] = "Thanks"
        session.save()
        with CaptureQueriesContext(connection) as queries:
            self.poll()
        self.assertGreater(len(queries), 3)  # went the long way

    @override_settings(KIOSK_WAIT_CACHE_SECONDS=0)
    def test_off_every_poll_is_rendered(self):
        self.poll()
        NfcReaderStatus.objects.update(is_online=False)
        self.assertContains(self.poll(), "Card reader not available")
        self.assertEqual(views._wait_rendered, {})
