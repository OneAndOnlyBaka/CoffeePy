"""Machine care (coffee/care.py): keys free and no orders while someone cleans the machine, the line keeps its
places, and a forgotten care ends by itself - from the kiosk (if the admin allows it) and the dashboard."""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from coffee import care, machine, privacy, turns
from coffee.models import AuditLogEntry, CoffeeSort, MachineDispense, MachineTurn, Member, NfcReaderStatus, NfcScan, Order
from dashboard.models import CoffeeMachine


class CareTestCase(TestCase):
    def setUp(self):
        CoffeeMachine.current()
        CoffeeMachine.objects.update(driver=CoffeeMachine.DRIVER_JURA_BLE, address="F4:57:52:42:0C:04", care_by_members=True)
        self.kaffee = CoffeeSort.objects.create(name="Kaffee", price=Decimal("0.50"), machine_strokes=1)
        machine.sync_products({"products": [
            {"code": 3, "name": "Coffee", "strokes": 1, "water_ml": 100, "brewable": True, "recipe": {}}]})
        self.connect()
        NfcReaderStatus.objects.create(pk=1, is_online=True)
        self.tom = Member.objects.create(uid=0xDDCCBBAA, nickname="Tom X.", favourite_coffee=self.kaffee,
                                         privacy_version=privacy.VERSION)
        self.ben = Member.objects.create(uid=2, nickname="Ben X.", privacy_version=privacy.VERSION)
        patcher = mock.patch.object(machine, "send", return_value=True)
        self.send = patcher.start()
        self.addCleanup(patcher.stop)
        self.client = Client()
        self.client.get(reverse("kiosk:index"))

    def connect(self, connected=True, phase="idle", lost_at=None):
        machine.store({"online": True, "status": "online", "state": {
            "connected": connected, "address": "F4:57:52:42:0C:04", "alerts": [], "blocking": [], "lost_at": lost_at,
            "progress": {"phase": phase, "product": 0}, "model": "E6 (EB)"}})

    def panel(self):
        return self.client.get(reverse("kiosk:panel"))

    def tap(self, uid="AABBCCDD"):
        NfcScan.objects.create(uid=uid, event=NfcScan.EVENT_INSERTED)
        return self.panel()

    def post(self, name):
        return self.client.post(reverse(f"kiosk:{name}"))

    def audited(self, action):
        return AuditLogEntry.objects.filter(action=action)


class CareRulesTestCase(CareTestCase):
    def test_keys_free_and_no_orders_until_done(self):
        self.assertTrue(machine.config_payload()["block_manual"])
        self.assertTrue(care.start("root"))
        self.assertEqual(self.send.call_args.args, ("config", machine.config_payload()))
        self.assertFalse(machine.config_payload()["block_manual"])
        self.assertFalse(machine.brewing_available() or machine.takes_orders())
        self.assertFalse(care.start("root"))  # runs already
        self.assertTrue(care.finish())
        self.assertTrue(machine.config_payload()["block_manual"] and machine.takes_orders())
        self.assertEqual(CoffeeMachine.current().care_by, "")
        self.assertFalse(care.finish())

    def test_not_without_a_machine_nor_while_it_brews(self):
        dispense = turns.start(turns.join(self.tom, self.kaffee, None, "kiosk"), MachineDispense.SOURCE_KIOSK)
        self.assertFalse(care.start("root"))
        machine.handle_event({"type": "brew_done", "request_id": dispense.request_id, "product": 3})
        turns.advance()
        CoffeeMachine.objects.update(driver="none")
        self.assertFalse(care.start("root"))

    def test_the_line_keeps_its_places(self):
        tom, ben = turns.join(self.tom, self.kaffee, None, "kiosk"), turns.join(self.ben, self.kaffee, None, "phone")
        self.assertEqual(tom.state, MachineTurn.CALLED)
        now = timezone.now()
        care.start("root", now)
        self.connect(connected=False, lost_at=now.timestamp())  # switched off for the cleaning
        later = now + timedelta(minutes=30)
        self.assertEqual([(t.pk, t.state) for t in turns.advance(later)], [(tom.pk, "waiting"), (ben.pk, "waiting")])
        care.finish(later)
        self.assertEqual(len(turns.advance(later + timedelta(seconds=60))), 2)  # time to come back, from the end on
        self.connect()
        self.assertEqual([t.state for t in turns.advance(later + timedelta(seconds=90))], ["called", "waiting"])

    def test_a_forgotten_one_ends_by_itself(self):
        now = timezone.now()
        care.housekeeping(now)  # none running
        care.start("root", now)
        care.housekeeping(now + timedelta(minutes=59))
        self.assertTrue(CoffeeMachine.current().in_care(now + timedelta(minutes=59)))
        end = now + timedelta(seconds=care.CARE_SECONDS)
        self.assertFalse(CoffeeMachine.current().in_care(end))
        care.housekeeping(end)
        self.assertIsNone(CoffeeMachine.current().care_since)
        self.assertEqual(self.audited("machine.care_end").get().details, "by itself")

    def test_a_running_programme_keeps_it_open_but_not_for_good(self):
        now = timezone.now()
        care.start("root", now)
        self.connect(phase="busy")
        care.housekeeping(now + timedelta(minutes=10))
        self.assertEqual(CoffeeMachine.current().care_until, now + timedelta(seconds=care.CARE_SECONDS))
        care.housekeeping(now + timedelta(minutes=59))
        self.assertEqual(CoffeeMachine.current().care_until, now + timedelta(minutes=69))
        longest = now + timedelta(seconds=care.CARE_MAX_SECONDS)
        care.housekeeping(longest - timedelta(minutes=1))
        self.assertEqual(CoffeeMachine.current().care_until, longest)
        care.housekeeping(longest)
        self.assertIsNone(CoffeeMachine.current().care_since)


class KioskCareTestCase(CareTestCase):
    def popup(self):
        return self.client.get(reverse("kiosk:machine_popup"))

    def test_only_if_the_admin_allows_it(self):
        self.assertContains(self.popup(), "Clean or descale the machine")
        CoffeeMachine.objects.update(care_by_members=False)
        self.assertNotContains(self.popup(), "Clean or descale the machine")
        self.assertNotContains(self.post("machine_care"), "Now tap your card")

    def test_a_member_starts_it_with_their_card_and_anyone_ends_it(self):
        waiting = self.post("machine_care")
        self.assertContains(waiting, "Now tap your card")
        self.assertEqual(waiting.content, self.panel().content)
        started = self.tap()
        self.assertContains(started, "The machine is yours")
        self.assertEqual(started.content, self.panel().content)
        self.assertIn("Tom X.", self.audited("machine.care_start").get().actor)
        wait = self.post("machine_cancel")
        self.assertContains(wait, "Machine care - no coffee right now")
        self.assertNotContains(wait, "Tom X.")  # a screen at a workplace
        self.assertContains(wait, 'data-panel-key="wait_for_card::care"')
        self.assertEqual(wait.content, self.panel().content)
        self.assertContains(self.popup(), "Care is done")
        self.assertNotContains(self.post("machine_care_done"), "no coffee right now")
        self.assertEqual(self.audited("machine.care_end").count(), 1)
        self.assertEqual(Order.objects.count(), 0)

    def test_without_a_card_nothing_happens(self):
        self.post("machine_care")
        self.assertContains(self.post("machine_cancel"), "Apply your card")
        self.assertContains(self.tap(), "Order now")  # an order as ever
        self.assertFalse(machine.in_care())

    def test_who_has_not_confirmed_the_privacy_notice_does_that_first(self):
        Member.objects.update(privacy_version=0)
        self.post("machine_care")
        self.assertNotContains(self.tap(), "The machine is yours")
        self.assertFalse(machine.in_care())

    def test_not_while_someone_brews(self):
        self.post("machine_care")
        turns.start(turns.join(self.ben, self.kaffee, None, "phone"), MachineDispense.SOURCE_PHONE)
        self.assertContains(self.tap(), "The machine is busy with another product.")
        self.assertFalse(machine.in_care())

    def test_orders_meanwhile(self):
        care.start("root")
        self.tap()
        refused = self.post("order_confirm")
        self.assertContains(refused, "please come back in a moment")
        self.assertEqual((MachineTurn.objects.count(), Order.objects.count()), (0, 0))
        self.client.get(reverse("kiosk:nav", args=["order"]))
        tea = CoffeeSort.objects.create(name="Tee", price=Decimal("0.20"), machine_strokes=1, without_machine=True)
        Member.objects.update(favourite_coffee=tea)
        self.tap()
        self.assertContains(self.post("order_confirm"), "Thank you")  # not the machine's: booked as ever

    def test_called_when_the_care_begins(self):
        self.tap()
        self.assertContains(self.post("order_confirm"), "Put your cup under the outlet")
        care.start("root")
        self.assertContains(self.panel(), "You keep your place - No. 1")
        self.assertContains(self.post("machine_start"), "You keep your place - No. 1")
        care.finish()
        self.assertContains(self.panel(), "Put your cup under the outlet")


class DashboardCareTestCase(CareTestCase):
    def setUp(self):
        super().setUp()
        User.objects.create_superuser(username="root", password="pw")
        self.client.login(username="root", password="pw")
        self.url = reverse("dashboard:device")

    def test_an_admin_starts_and_ends_it_whatever_members_may(self):
        CoffeeMachine.objects.update(care_by_members=False)
        self.assertContains(self.client.post(self.url, {"form": "care_start"}, follow=True), "(root)")
        self.assertContains(self.client.get(reverse("dashboard:index")), "being cleaned")
        self.assertContains(self.client.post(self.url, {"form": "care_start"}, follow=True), "Not now")
        self.client.post(self.url, {"form": "care_end"})
        self.assertFalse(machine.in_care())
        self.assertEqual((self.audited("machine.care_start").count(), self.audited("machine.care_end").count()), (1, 1))

    def test_the_option(self):
        self.client.post(self.url, {"form": "settings", "driver": "jura_ble", "adapter": "usb", "block_manual": "on"})
        self.assertFalse(CoffeeMachine.current().care_by_members)
