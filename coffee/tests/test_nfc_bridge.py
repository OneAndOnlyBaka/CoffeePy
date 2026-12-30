"""What the card reader's bridge does when its reader gets stuck (nfc-cardreader/bridge.py, usb_reset.py):
it has to say "offline" and end, so the container's restart can reset the USB port. On 2026-12-11 it said
"online" for four hours. pyscard is not installed here - the reader is a stand-in."""
import importlib.util
import pathlib
import sys
import tempfile
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase

STUBS = ("smartcard", "smartcard.CardMonitoring", "smartcard.Exceptions", "smartcard.scard", "smartcard.System",
         "smartcard.util", "paho", "paho.mqtt", "paho.mqtt.client")


def load():
    """The reader's bridge under a name of its own: coffee-machine/ has a bridge.py, too."""
    folder = str(settings.BASE_DIR / "nfc-cardreader")
    modules = {name: mock.MagicMock() for name in STUBS}
    modules["smartcard.CardMonitoring"].CardObserver = object
    modules["smartcard.Exceptions"].CardConnectionException = OSError
    modules["smartcard.Exceptions"].NoCardException = LookupError
    sys.path.insert(0, folder)
    try:
        with mock.patch.dict(sys.modules, modules):
            usb_reset = importlib.import_module("usb_reset")
            spec = importlib.util.spec_from_file_location("nfc_bridge", folder + "/bridge.py")
            bridge = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(bridge)
    finally:
        sys.path.remove(folder)
    return bridge, usb_reset


bridge, usb_reset = load()
NO_CARD = [0xD5, 0x4B, 0x00, 0x90, 0x00]


class FakeReader(bridge.Reader):
    def __init__(self, *answers):
        self.name, self.no_answers, self.answers, self.closed = "ACR122U", 0, list(answers), False

    def escape(self, command):
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def close(self):
        self.closed = True


CONFIGURED = ([0x90, 0x00], [0x90, 0x7F], [0x90, 0x00])


class ReaderStuckTestCase(SimpleTestCase):
    def setUp(self):
        self.publisher, self.watchdog = mock.Mock(), bridge.Watchdog(end=mock.Mock())
        for patch in (mock.patch.object(bridge.time, "sleep"), mock.patch.object(bridge.log, "warning"),
                      mock.patch.object(bridge.log, "error"), mock.patch.object(bridge.log, "info"),
                      mock.patch.object(bridge, "_list_readers", return_value=["ACR122U"])):
            patch.start()
            self.addCleanup(patch.stop)

    def session(self, reader, plugged_in="001/004"):
        with mock.patch.object(bridge, "Reader", return_value=reader), \
                mock.patch.object(bridge, "find_reader", return_value=plugged_in):
            bridge.run_session(self.publisher, self.watchdog)

    def statuses(self):
        return [call.args[0] for call in self.publisher.publish_status.call_args_list]

    def test_settings_that_do_not_get_through_are_a_stuck_reader(self):
        reader = FakeReader(bridge.ReaderError("Transaction failed."))
        with self.assertRaises(bridge.ReaderStuck):
            self.session(reader)
        self.assertNotIn(True, self.statuses())  # what it said for four hours
        self.assertTrue(reader.closed)

    def test_unplugged_is_not_stuck(self):
        self.session(FakeReader(bridge.ReaderError("gone")), plugged_in=None)
        self.assertNotIn(True, self.statuses())

    def test_a_single_failure_is_only_opened_anew(self):
        self.session(FakeReader(*CONFIGURED, NO_CARD, bridge.ReaderError("Transaction failed.")))
        self.assertEqual(self.statuses()[0], True)
        self.assertEqual(self.statuses()[-1], False)

    def test_answers_that_are_none_end_the_session(self):
        reader = FakeReader(*CONFIGURED, *[[0x63, 0x00]] * (bridge.NO_ANSWER_LIMIT - 1), NO_CARD,
                            *[[0x63, 0x00]] * bridge.NO_ANSWER_LIMIT)
        self.session(reader)
        self.assertEqual(reader.answers, [])  # one real answer in between starts the count again
        self.assertEqual(self.statuses()[-1], False)

    def test_the_watchdog_ends_a_bridge_that_hangs(self):
        self.watchdog.check()
        self.watchdog.end.assert_not_called()
        self.watchdog.last -= bridge.STUCK_SECONDS + 1
        self.watchdog.check()
        self.watchdog.end.assert_called_once_with()

    def wait(self, plugged_in):
        self.watchdog.last = 0
        with mock.patch.object(bridge, "_list_readers", side_effect=[[], ["ACR122U"]]), \
                mock.patch.object(bridge, "find_reader", return_value=plugged_in):
            bridge.wait_for_reader(self.watchdog)
        return self.watchdog.last > 0

    def test_waiting_for_a_reader_is_fine_only_without_one_on_the_bus(self):
        self.assertTrue(self.wait(None))
        self.assertFalse(self.wait("001/004"))

    def test_stuck_ends_the_bridge(self):
        with mock.patch.object(bridge, "MqttPublisher"), mock.patch.object(bridge, "wait_for_reader"), \
                mock.patch.object(bridge, "Watchdog", return_value=self.watchdog), \
                mock.patch.object(self.watchdog, "start"), \
                mock.patch.object(bridge, "run_session", side_effect=bridge.ReaderStuck("no")):
            bridge.main()
        self.watchdog.end.assert_called_once_with()


class UsbResetTestCase(SimpleTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.sysfs, self.devfs = pathlib.Path(folder.name, "sys"), pathlib.Path(folder.name, "dev")
        (self.devfs / "001").mkdir(parents=True)
        self.device("1-1", "0424", "9514", 2)
        (self.sysfs / "1-1:1.0").mkdir()  # an interface: no ids
        ioctl, output = mock.patch.object(usb_reset.fcntl, "ioctl"), mock.patch("builtins.print")
        self.ioctl = ioctl.start()
        output.start()
        self.addCleanup(ioctl.stop)
        self.addCleanup(output.stop)

    def device(self, name, vendor, product, number):
        folder = self.sysfs / name
        folder.mkdir(parents=True)
        for key, value in (("idVendor", vendor), ("idProduct", product), ("busnum", 1), ("devnum", number)):
            (folder / key).write_text(f"{value}\n")
        (self.devfs / "001" / f"{number:03d}").touch()

    def test_only_the_reader_is_reset(self):
        self.assertFalse(usb_reset.reset_reader(self.sysfs, self.devfs))
        self.ioctl.assert_not_called()
        self.device("1-1.2", "072f", "2200", 4)
        self.assertEqual(usb_reset.find_reader(self.sysfs), "001/004")
        self.assertTrue(usb_reset.reset_reader(self.sysfs, self.devfs))
        self.assertEqual(self.ioctl.call_args.args[1:], (usb_reset.USBDEVFS_RESET, 0))

    def main(self):
        with mock.patch.object(usb_reset.time, "sleep"):
            return usb_reset.main(self.sysfs, self.devfs, self.sysfs.parent / "renumbered")

    def test_a_reader_that_comes_back_renumbered_restarts_once_without_a_reset(self):
        self.assertEqual(self.main(), 0)  # none plugged in
        self.device("1-1.2", "072f", "2200", 4)
        self.assertEqual(self.main(), 0)
        self.ioctl.side_effect = lambda *args: (self.sysfs / "1-1.2" / "devnum").write_text("7")
        self.assertEqual(self.main(), usb_reset.RESTART)
        self.ioctl.reset_mock()
        self.assertEqual(self.main(), 0)  # still renumbered, but this start leaves the reader alone
        self.ioctl.assert_not_called()
        self.assertEqual(self.main(), usb_reset.RESTART)  # and the one after that tries again

    def test_a_reset_that_fails_is_not_fatal(self):
        self.device("1-1.2", "072f", "2200", 4)
        self.ioctl.side_effect = OSError("no")
        self.assertFalse(usb_reset.reset_reader(self.sysfs, self.devfs))
