"""The coffee machine bridge's pure parts (coffee-machine/codec.py, policy.py, ha.py) - fed with the
frames a JURA E6 sent on 2026-11-06, decoded, so a change that misreads them shows here and not
only at the machine. The bridge itself needs bleak and a machine; these need neither."""
import json
import sys

from django.conf import settings
from django.test import SimpleTestCase

sys.path.insert(0, str(settings.BASE_DIR / "coffee-machine"))
import codec  # noqa: E402
import ha  # noqa: E402
import policy  # noqa: E402

sys.path.pop(0)

H = bytes.fromhex
# A manual espresso (key 0x2a, strength 8, 50 ml) and one asked for over Bluetooth (key 0x0a,
# strength 6, 45 ml, high temperature).
MANUAL = [
    "2a00000000000000000000000000000100000000",
    "2a39020808000affffffff11ffff110000ff0000",
    "2a21028f030a0000000000000000000000000000",
    "2a3c020808000affffffff11ffff110000ff0000",
    "2a3c020808050affffffff11ffff110032ff0000",
    "2a3e020000000000000000000000000000000000",
]
APP_STARTING = "0a390206060009ffffffff22ffff110000ff0000"
COUNTERS = ("0010760000000004a8000a5100013700ffff00000000ffff00001400ffff00ffff00ffff00ffff00001d00ffff00ffff00ff"
            "ff00000000000000000c00ffff00ffff00ffff00ffff00ffff00ffff00ffff00ffff00ffff00ffff00ffff00ffff00000000"
            "000000000000000000ffff00ffff00ffff00ffff00000000000000000000000000ffff00ffff00ffff00ffff000000000000"
            "00000000000000ffff00ffff00ffff00ffff0000000000000000000000000000000000000000000000000000000000000000")


class CodecTestCase(SimpleTestCase):
    def test_progress_of_a_manual_espresso(self):
        phases = [codec.progress(H(f))["phase"] for f in MANUAL]
        self.assertEqual(phases, ["idle", "starting", "heating", "dispensing", "dispensing", "done"])
        self.assertEqual(codec.progress(H(MANUAL[0]))["product"], 0)
        starting = codec.progress(H(MANUAL[1]))
        self.assertEqual((starting["product"], starting["strength"], starting["water_ml"], starting["temperature"]),
                         (2, 8, 50, 1))
        self.assertEqual(codec.progress(H(MANUAL[4]))["percent"], 50)
        self.assertEqual(codec.progress(H(MANUAL[2]))["percent"], 30)

    def test_the_recipe_of_a_brew_asked_for(self):
        frame = codec.progress(H(APP_STARTING))
        self.assertEqual((frame["strength"], frame["water_ml"], frame["temperature"]), (6, 45, 2))

    def test_short_and_unknown_frames(self):
        self.assertEqual(codec.progress(b"")["phase"], "idle")
        self.assertEqual(codec.progress(H("2a24"))["phase"], "busy")  # py-jura's "ready", never seen on an E6
        self.assertNotIn("percent", codec.progress(H("2a2102000000"[:12] + "00"))
                         )  # heating without a step count
        self.assertTrue(codec.is_active(codec.STATE_DISPENSING))
        self.assertFalse(codec.is_active(codec.STATE_DONE))

    def test_a_frame_for_another_key_is_not_believed(self):
        self.assertTrue(codec.sound(H(MANUAL[0]), 0x2A))
        self.assertTrue(codec.sound(H(APP_STARTING), 0x0A))
        self.assertFalse(codec.sound(H(APP_STARTING), 0x2A))
        self.assertFalse(codec.sound(b"\x2a", 0x2A))

    def test_a_garbled_frame_needs_a_second_read(self):
        """The two status frames the E6 sent through a Pi 3's own Bluetooth on 2026-11-23, 1.5 s apart."""
        good, garbled = H("2a000400000d0000000000000000000000000006"), H("2a000400000ddcde8026f318a4abfaa8d258a763")
        self.assertTrue(codec.sound(garbled, 0x2A))  # the key byte survived - not enough on its own
        self.assertIsNone(codec.confirmed(good, garbled, good))
        self.assertEqual(codec.confirmed(good, good, None), good)  # unchanged: no second read needed
        changed = H("2a000400000c0000000000000000000000000006")
        self.assertEqual(codec.confirmed(good, changed, changed), changed)
        self.assertEqual(codec.confirmed(None, good, good), good)  # the first frame of a session

    def test_counters(self):
        counted = codec.counters(H(COUNTERS))
        self.assertEqual(counted["total"], 4214)
        self.assertEqual({k: v for k, v in counted["products"].items() if v},
                         {0x02: 1192, 0x03: 2641, 0x04: 311, 0x08: 20, 0x0D: 29, 0x13: 12})
        self.assertNotIn(0x05, counted["products"])  # 0xFFFF: no such product on this machine
        self.assertEqual(codec.counters(b""), {"total": 0, "products": {}})

    def test_maintenance(self):
        result = codec.maintenance(H("002500100003006316e00044"), bytes([40, 7, 101]),
                                   ("cleaning", "filter_change", "decalc", "cappu_rinse", "coffee_rinse",
                                    "cappu_clean", "unknown"), ("cleaning", "filter_change", "decalc", "more"))
        self.assertEqual(result["counters"], {"cleaning": 37, "filter_change": 16, "decalc": 3, "cappu_rinse": 99,
                                              "coffee_rinse": 5856, "cappu_clean": 68})
        self.assertEqual(result["percent"], {"cleaning": 40, "filter_change": 7})  # 101: not a percentage

    def test_alert_bits(self):
        # The E6 idle and ready: coffee_ready (13), energy_safe (36), active_rf_filter (37).
        self.assertEqual(codec.alert_bits(H("2a000400000c0000")), [13, 36, 37])

    def test_advertisement(self):
        self.assertEqual(codec.advertisement(H("2a050803113c1ad020")), (0x2A, 15377))
        self.assertIsNone(codec.advertisement(b""))  # some advertisements come without it
        self.assertIsNone(codec.advertisement(b"\x2a\x05"))
        self.assertIsNone(codec.advertisement(H("2a050803000000")))  # article 0: after a reset of the Pi's radio


class BrewTrackerTestCase(SimpleTestCase):
    def feed(self, tracker, frames, start=0.0):
        events = []
        for i, frame in enumerate(frames):
            events += tracker.update(codec.progress(H(frame)), start + i)
        return events

    def test_how_far_a_brew_got(self):
        """The highest progress while pouring goes with "done" - a brew stopped at the keys ends below 100."""
        tracker = policy.BrewTracker()
        tracker.expect("r1", 2, 0.0)
        events = self.feed(tracker, [MANUAL[0], MANUAL[1], MANUAL[3], MANUAL[4], MANUAL[5]])
        done = next(e for e in events if e["type"] == "brew_done")
        self.assertEqual(done["percent"], codec.progress(H(MANUAL[4]))["percent"])

    def test_a_brew_asked_for(self):
        tracker = policy.BrewTracker()
        tracker.expect("r1", 2, 0.0)
        self.assertTrue(tracker.busy())
        frames = [MANUAL[0], MANUAL[2], APP_STARTING, MANUAL[4], MANUAL[5], MANUAL[5]]
        events = self.feed(tracker, frames)
        self.assertEqual([e["type"] for e in events], ["brew_started", "brew_done"])
        self.assertEqual((events[0]["request_id"], events[0]["source"]), ("r1", "app"))
        # The recipe as the machine reported it - from the brew-start frame, the later ones carry
        # the dispensing frame's (here the manual one's 50 ml, a fixture shortcut).
        self.assertEqual(events[1]["product"], 2)
        self.assertIn("water_ml", events[1])
        self.assertFalse(tracker.busy())

    def test_a_brew_at_the_machine(self):
        events = self.feed(policy.BrewTracker(), MANUAL)
        self.assertEqual([(e["type"], e["source"], e["request_id"]) for e in events],
                         [("brew_started", "manual", None), ("brew_done", "manual", None)])
        self.assertEqual((events[1]["water_ml"], events[1]["strength"]), (50, 8))

    def test_another_product_than_asked_for_is_the_machines(self):
        tracker = policy.BrewTracker()
        tracker.expect("r1", 3, 0.0)  # coffee asked for, an espresso chosen at the machine
        events = self.feed(tracker, MANUAL[:2])
        self.assertEqual(events[0]["source"], "manual")
        self.assertIsNotNone(tracker.pending)

    def test_a_brew_that_never_starts(self):
        tracker = policy.BrewTracker()
        tracker.expect("r1", 2, 0.0, source="free")
        events = tracker.update(codec.progress(H(MANUAL[0])), policy.START_TIMEOUT + 1)
        self.assertEqual(events, [{"type": "brew_failed", "request_id": "r1", "source": "free", "product": 2,
                                   "reason": "not started"}])

    def test_a_brew_that_stalls(self):
        tracker = policy.BrewTracker()
        self.feed(tracker, MANUAL[:2])
        events = tracker.update(codec.progress(H(MANUAL[1])), policy.STALL_TIMEOUT + 5)
        self.assertEqual(events[0]["reason"], "stalled")
        self.assertFalse(tracker.busy())

    def test_a_missed_done_frame(self):
        events = self.feed(policy.BrewTracker(), [MANUAL[1], MANUAL[3], MANUAL[0]])
        self.assertEqual([e["type"] for e in events], ["brew_started", "brew_done"])

    def test_the_connection_lost(self):
        tracker = policy.BrewTracker()
        tracker.expect("r1", 2, 0.0)
        self.assertEqual(tracker.lost()[0]["reason"], "disconnected")
        self.feed(tracker, MANUAL[:2])
        self.assertEqual(tracker.lost(), [])  # a brew that ran: the app decides
        self.assertFalse(tracker.busy())


class BrewChainTestCase(SimpleTestCase):
    """n cups of one recipe in a row (policy.BrewChain): the next once the machine is ready again,
    the rest given up when one fails or the machine stays blocked."""

    def chain(self, n=3):
        return policy.BrewChain([f"r{i}" for i in range(1, n + 1)], 3, {"strength": 7}, "app")

    def test_a_cup_stopped_at_the_machine_ends_the_chain(self):
        chain = self.chain(3)
        done = {"type": "brew_done", "request_id": "r1", "percent": 90}  # what a whole one says, too
        self.assertEqual(chain.step([done], False, True, False, False, 0), [])
        self.assertEqual(chain.step([], False, True, True, False, 10), [("start", "r2")])
        self.assertEqual(chain.step([{**done, "request_id": "r2", "percent": 10}], False, True, False, False, 40),
                         [("fail", "r3", "stopped")])
        self.assertEqual(chain.step([], False, True, True, False, 60), [])

    def done(self, rid):
        return [{"type": "brew_done", "request_id": rid}]

    def test_the_cups_follow_each_other_once_ready(self):
        chain = self.chain()
        self.assertEqual(chain.cup("r2"), (2, 3))
        self.assertEqual(chain.step([], True, False, False, False, 0), [])  # the first one runs
        self.assertEqual(chain.step(self.done("r1"), False, True, False, False, 10), [])
        self.assertEqual(chain.step([], False, True, False, False, 12), [])  # idle, not ready yet
        self.assertEqual(chain.step([], False, True, True, False, 16), [("start", "r2")])
        self.assertEqual(chain.step([], True, False, False, False, 17), [])
        chain.step(self.done("r2"), False, True, False, False, 40)
        self.assertEqual(chain.step([], False, True, False, False, 40 + policy.READY_FALLBACK), [("start", "r3")])
        chain.step(self.done("r3"), False, True, True, False, 80)
        self.assertEqual(chain.step([], False, True, True, False, 90), [])
        self.assertTrue(chain.over)

    def test_the_e6_stays_done_between_the_cups(self):
        """What the E6 sent on 2026-11-23: after cup 1 the phase stays "done" (never "idle") until the
        next command, and "coffee_ready" comes back 30 s later - that is when cup 2 has to start."""
        chain = self.chain(2)
        at_rest = policy.at_rest("done")
        self.assertEqual(chain.step(self.done("r1"), False, at_rest, False, False, 0), [])
        self.assertEqual(chain.step([], False, at_rest, False, False, 20), [])
        self.assertEqual(chain.step([], False, at_rest, True, False, 30), [("start", "r2")])
        self.assertFalse(policy.at_rest("dispensing"))

    def test_a_failed_cup_ends_the_chain(self):
        chain = self.chain()
        chain.step(self.done("r1"), False, True, True, False, 10)
        chain.step([], False, True, True, False, 20)
        actions = chain.step([{"type": "brew_failed", "request_id": "r2", "reason": "stalled"}], False, True, True, False, 30)
        self.assertEqual(actions, [("fail", "r3", "previous cup failed: stalled")])
        self.assertTrue(chain.over)
        self.assertEqual(chain.lost(), [])

    def test_blocked_waits_then_gives_up(self):
        chain = self.chain(2)
        chain.step(self.done("r1"), False, True, True, False, 0)
        self.assertEqual(chain.step([], False, True, True, True, 30), [])  # tank empty - refilled in time?
        self.assertEqual(chain.step([], False, True, True, True, policy.READY_TIMEOUT), [("fail", "r2", "blocked")])

    def test_a_lost_connection_fails_what_wasnt_made(self):
        chain = self.chain()
        self.assertEqual(chain.lost(), [("fail", "r2", "disconnected"), ("fail", "r3", "disconnected")])


class LockTestCase(SimpleTestCase):
    def test_locks_unlocks_and_waits(self):
        self.assertTrue(policy.needs_lock(True, [], -100, 0))
        self.assertIsNone(policy.needs_lock(True, ["lockedkeys"], -100, 0))
        self.assertIsNone(policy.needs_lock(True, [], -5, 0))  # sent 5 s ago: the machine takes ~3 s
        self.assertFalse(policy.needs_lock(False, ["lockedkeys"], -100, 0))
        self.assertIsNone(policy.needs_lock(False, [], -100, 0))


class HomeAssistantTestCase(SimpleTestCase):
    def test_discovery(self):
        state = {"address": "F4:57:52:42:0C:04", "model": "E6 (EB)", "firmware": "EF532M V02.03"}
        products = [{"code": 2, "name": "Espresso"}, {"code": 13, "name": "Hot Water"}]
        configs = dict(ha.configs("coffeemachine", "homeassistant", state, products, brew_buttons=False))
        node = "coffeepy_machine_f4_57_52_42_0c_04"
        water = json.loads(configs[f"homeassistant/binary_sensor/{node}/fill_water/config"])
        self.assertEqual(water["availability_topic"], "coffeemachine/status")
        self.assertEqual(water["device"]["model"], "E6 (EB)")
        self.assertIn("fill_water", water["value_template"])
        count = json.loads(configs[f"homeassistant/sensor/{node}/count_13/config"])
        self.assertEqual((count["state_topic"], count["state_class"]), ("coffeemachine/counters", "total_increasing"))
        self.assertEqual(len({json.loads(c)["unique_id"] for c in configs.values()}), len(configs))
        self.assertFalse([t for t in configs if "/button/" in t])  # brewing from HA: off unless asked for

    def test_brew_buttons_count_as_brews_at_the_machine(self):
        configs = dict(ha.configs("cm", "ha", {}, [{"code": 2, "name": "Espresso"}], brew_buttons=True))
        button = json.loads(next(c for t, c in configs.items() if "/button/" in t))
        self.assertEqual(json.loads(button["payload_press"]), {"action": "brew", "product": 2, "source": "ha"})
        self.assertEqual(button["command_topic"], "cm/cmd")


class ConnectTimeoutTestCase(SimpleTestCase):
    """A connect that never finishes ends the session (bridge.CONNECT_TIMEOUT) - on 2026-11-23 one waited five
    hours for BlueZ, and the machine stayed "not connected" until the bridge was restarted by hand."""

    def test_a_hanging_connect_is_given_up(self):
        import asyncio  # noqa: PLC0415
        import types  # noqa: PLC0415
        from unittest import mock  # noqa: PLC0415

        sys.path.insert(0, str(settings.BASE_DIR / "coffee-machine"))
        try:
            import bridge  # noqa: PLC0415 - paho, no bleak
        finally:
            sys.path.pop(0)

        class Hanging:
            def __init__(self, address):
                self.address = address

            async def connect(self):
                await asyncio.Event().wait()

        machine = bridge.Bridge()
        machine.client = mock.Mock()
        with mock.patch.object(bridge, "CONNECT_TIMEOUT", 0.05):
            with self.assertRaises(TimeoutError):
                asyncio.run(machine.session(types.SimpleNamespace(JuraBle=Hanging)))
        self.assertFalse(machine.state["connected"])
        self.assertIn("no connection within", machine.state["error"])

    def test_the_session_is_quiet_while_idle_and_says_when_the_link_went(self):
        """Every read goes over the Pi's own radio: idle, the progress is read every IDLE_PROGRESS_SECONDS;
        brewing, every PROGRESS_SECONDS. A session the link ended without an exception leaves a log line."""
        import asyncio  # noqa: PLC0415
        import types  # noqa: PLC0415
        from unittest import mock  # noqa: PLC0415

        sys.path.insert(0, str(settings.BASE_DIR / "coffee-machine"))
        try:
            import bridge  # noqa: PLC0415
        finally:
            sys.path.pop(0)

        phases = ["idle", "dispensing", "idle"]

        class Machine:
            article = 15377

            def __init__(self, address):
                self.reads = 0

            @property
            def connected(self):
                return self.reads < len(phases)

            async def connect(self):
                pass

            async def about(self):
                return {"firmware": "EF532M V02.03", "bluefrog": "V05.08F"}

            def products(self, counted=()):
                return []

            async def progress(self):
                self.reads += 1
                return {"state": self.reads, "phase": phases[self.reads - 1], "product": 0}

            async def alerts(self):
                return []

            async def counters(self):
                return {}

            async def disconnect(self):
                pass

        machine = bridge.Bridge()
        machine.client = mock.Mock()
        pauses = []

        async def pause(seconds):
            pauses.append(seconds)

        fake_py_jura = types.SimpleNamespace(machines=types.SimpleNamespace(ARTICLE_NAMES={15377: "E6 (EB)"}))
        with mock.patch.dict(sys.modules, {"py_jura": fake_py_jura, "py_jura.machines": fake_py_jura.machines}), \
                mock.patch.object(machine, "pause", pause), mock.patch.object(machine, "read_counters", mock.AsyncMock()), \
                self.assertLogs("coffee-machine", "INFO") as logs:
            asyncio.run(machine.session(types.SimpleNamespace(JuraBle=Machine)))
        self.assertEqual(pauses, [bridge.IDLE_PROGRESS_SECONDS, bridge.PROGRESS_SECONDS, bridge.IDLE_PROGRESS_SECONDS])
        self.assertTrue(any("session ended after" in line and "connection lost" in line for line in logs.output))

    def test_a_message_ends_the_pause(self):
        import asyncio  # noqa: PLC0415
        import time  # noqa: PLC0415
        from unittest import mock  # noqa: PLC0415

        sys.path.insert(0, str(settings.BASE_DIR / "coffee-machine"))
        try:
            import bridge  # noqa: PLC0415
        finally:
            sys.path.pop(0)

        machine = bridge.Bridge()
        machine.client = mock.Mock()

        async def run():
            machine.loop = asyncio.get_running_loop()
            started = time.monotonic()
            machine.loop.call_later(0.05, machine._on_message, None, None,
                                    mock.Mock(topic="coffeemachine/cmd", payload=b'{"action": "refresh"}'))
            await machine.pause(5)
            woke = time.monotonic() - started
            await machine.pause(0.01)  # nothing new: the full pause, however short
            machine.inbox.put_nowait(("cmd", {}))
            before = time.monotonic()
            await machine.pause(5)  # something already waiting: no pause at all
            return woke, time.monotonic() - before

        woke, waited = asyncio.run(run())
        self.assertLess(woke, 1)
        self.assertLess(waited, 1)

    def test_since_when_the_machine_is_gone(self):
        """Switched off is "not found" (drivers.jura_ble.NotFound): since when goes into the state - the kiosk's
        night follows it - and only a connection clears it."""
        import asyncio  # noqa: PLC0415
        import types  # noqa: PLC0415
        from unittest import mock  # noqa: PLC0415

        sys.path.insert(0, str(settings.BASE_DIR / "coffee-machine"))
        try:
            import bridge  # noqa: PLC0415
        finally:
            sys.path.pop(0)

        class Gone(Exception):
            missing = True

        outcome = {"exc": Gone("F4:57:52:42:0C:04 not found")}

        class Machine:
            def __init__(self, address):
                pass

            async def connect(self):
                raise outcome["exc"]

        machine = bridge.Bridge()
        machine.client = mock.Mock()
        module = types.SimpleNamespace(JuraBle=Machine)
        with mock.patch.object(bridge.time, "time", return_value=1000.0), self.assertRaises(Gone):
            asyncio.run(machine.session(module))
        self.assertEqual(machine.state["missing_since"], 1000.0)
        with mock.patch.object(bridge.time, "time", return_value=2000.0), self.assertRaises(Gone):
            asyncio.run(machine.session(module))
        self.assertEqual(machine.state["missing_since"], 1000.0)  # still since the first time
        outcome["exc"] = RuntimeError("Operation already in progress")  # the radio, not the machine
        with mock.patch.object(bridge.time, "time", return_value=1500.0), self.assertRaises(RuntimeError):
            asyncio.run(machine.session(module))
        self.assertIsNone(machine.state["missing_since"])  # says nothing about the machine: the kiosk stays on
        outcome["exc"] = Gone("F4:57:52:42:0C:04 not found")
        with mock.patch.object(bridge.time, "time", return_value=3000.0), self.assertRaises(Gone):
            asyncio.run(machine.session(module))
        self.assertEqual(machine.state["missing_since"], 1000.0)  # not found again: off since the first time
        # Off for long when the radio's trouble begins: still off through its first minutes, then nobody knows
        outcome["exc"] = RuntimeError("No Bluetooth adapters found.")
        for at, said in ((9000.0, 1000.0), (9000.0 + bridge.RADIO_GRACE_SECONDS - 1, 1000.0),
                         (9000.0 + bridge.RADIO_GRACE_SECONDS, None)):
            with mock.patch.object(bridge.time, "time", return_value=at), self.assertRaises(RuntimeError):
                asyncio.run(machine.session(module))
            self.assertEqual(machine.state["missing_since"], said)
        outcome["exc"] = Gone("F4:57:52:42:0C:04 not found")
        with mock.patch.object(bridge.time, "time", return_value=9700.0), self.assertRaises(Gone):
            asyncio.run(machine.session(module))
        outcome["exc"] = RuntimeError("Operation already in progress")  # new trouble: its minutes count anew
        with mock.patch.object(bridge.time, "time", return_value=9800.0), self.assertRaises(RuntimeError):
            asyncio.run(machine.session(module))
        self.assertEqual(machine.state["missing_since"], 1000.0)

        class Back(Machine):  # switched on again: connects; the test ends the session right after
            article = 15377
            connected = False  # what the session's cleanup asks

            async def connect(self):
                pass

            async def about(self):
                return {"firmware": "EF532M V02.03", "bluefrog": "V05.08F"}

            def products(self, counted):
                raise RuntimeError("enough")

            async def disconnect(self):
                pass

        fake_py_jura = types.SimpleNamespace(machines=types.SimpleNamespace(ARTICLE_NAMES={15377: "E6 (EB)"}))
        with mock.patch.dict(sys.modules, {"py_jura": fake_py_jura, "py_jura.machines": fake_py_jura.machines}):
            with self.assertRaises(RuntimeError):
                asyncio.run(machine.session(types.SimpleNamespace(JuraBle=Back)))
        self.assertIsNone(machine.state["missing_since"])  # and stays so when that session ends

    def test_the_state_says_since_when_the_connection_is_gone(self):
        """lost_at: whoever is in line waits for the connection from then on (coffee/turns.py)."""
        from unittest import mock  # noqa: PLC0415

        sys.path.insert(0, str(settings.BASE_DIR / "coffee-machine"))
        try:
            import bridge  # noqa: PLC0415
        finally:
            sys.path.pop(0)
        machine = bridge.Bridge()
        machine.client = mock.Mock()
        machine.publish_state(connected=False)
        self.assertIsNone(machine.state.get("lost_at"))  # never connected: nothing was lost
        machine.publish_state(connected=True)
        self.assertIsNone(machine.state["lost_at"])
        with mock.patch.object(bridge.time, "time", return_value=1000.0):
            machine.publish_state(connected=False)
        with mock.patch.object(bridge.time, "time", return_value=1060.0):
            machine.publish_state(connected=False, error="not found", force=True)
        self.assertEqual(machine.state["lost_at"], 1000.0)  # since the drop, not the last attempt

    def test_stop_ends_the_chain(self):
        import asyncio  # noqa: PLC0415
        from unittest import mock  # noqa: PLC0415

        sys.path.insert(0, str(settings.BASE_DIR / "coffee-machine"))
        try:
            import bridge  # noqa: PLC0415
            import policy as rules  # noqa: PLC0415
        finally:
            sys.path.pop(0)
        machine, jura = bridge.Bridge(), mock.Mock(connected=True, lock=mock.AsyncMock())
        machine.client = mock.Mock()
        machine.tracker = rules.BrewTracker()
        machine.event = mock.Mock()
        machine.chain = rules.BrewChain(["a", "b", "c"], 3, {}, "app")
        machine.tracker.expect("a", 3, 0.0)
        asyncio.run(machine.command(jura, {"id": "x", "action": "stop"}))  # someone else's: nothing
        machine.event.assert_not_called()
        asyncio.run(machine.command(jura, {"id": "a", "action": "stop"}))
        self.assertEqual([(c.args[0]["request_id"], c.args[0]["reason"]) for c in machine.event.call_args_list],
                         [("b", "stopped"), ("c", "stopped")])

    def test_the_keys_are_free_while_it_brews(self):
        """Unlocked with the product's start, locked again right after its end."""
        import asyncio  # noqa: PLC0415
        from unittest import mock  # noqa: PLC0415

        sys.path.insert(0, str(settings.BASE_DIR / "coffee-machine"))
        try:
            import bridge  # noqa: PLC0415
        finally:
            sys.path.pop(0)
        machine = bridge.Bridge()
        machine.client = mock.Mock()
        machine.config["block_manual"] = True
        sent, steps = [], iter(["idle", "idle", "starting", "dispensing", "dispensing", "idle", "idle"])
        frames = {"idle": MANUAL[0], "starting": MANUAL[1], "dispensing": MANUAL[3]}

        class Jura:
            connected, article, locked, step = True, 15377, False, ""

            def __init__(self, address):
                pass

            async def progress(self):
                self.step = next(steps, "")
                if not self.step:
                    self.connected = False
                    raise RuntimeError("test over")
                return codec.progress(H(frames[self.step]))

            async def alerts(self):
                return [{"key": "lockedkeys", "blocking": False}] if self.locked else []

            async def lock(self, locked):
                self.locked = locked
                sent.append((self.step, locked))

            connect = disconnect = mock.AsyncMock()
            about = mock.AsyncMock(return_value={"firmware": "", "bluefrog": ""})

        stubs = {"py_jura": mock.Mock(machines=mock.Mock(ARTICLE_NAMES={}))}
        with mock.patch.dict(sys.modules, stubs), mock.patch.object(bridge, "machine_class", return_value=Jura), \
                mock.patch.object(machine, "publish_products", mock.AsyncMock()), \
                mock.patch.object(machine, "pause", mock.AsyncMock(), create=True), \
                mock.patch.object(machine, "_idle", mock.AsyncMock()), \
                mock.patch.object(machine, "handle", mock.AsyncMock()):
            try:
                asyncio.run(machine.session(None))
            except RuntimeError:
                pass
        self.assertEqual(sent[:3], [("idle", True), ("starting", False), ("idle", True)])  # never while busy

    def test_ready_for_the_next_brew(self):
        sys.path.insert(0, str(settings.BASE_DIR / "coffee-machine"))
        try:
            import policy as rules  # noqa: PLC0415
        finally:
            sys.path.pop(0)
        ready = rules.Readiness(0)
        self.assertTrue(ready.update("idle", ["coffee_ready"], 0))  # just connected
        self.assertFalse(ready.update("dispensing", ["coffee_ready"], 10))
        self.assertFalse(ready.update("done", ["coffee_ready"], 20))  # the message from before the product
        self.assertFalse(ready.update("done", [], 30))
        self.assertTrue(ready.update("done", ["coffee_ready"], 50))
        self.assertTrue(ready.update("done", [], 20 + rules.READY_SILENT))  # a model that never says it

    def test_a_machine_that_is_off_is_looked_for_seldom_and_briefly(self):
        """Every scan's start and stop is where the Pi's own radio sticks: after ABSENT_AFTER attempts that found
        nothing, short scans every ABSENT_PAUSE - in full again once anything but "not found" happens."""
        import asyncio  # noqa: PLC0415
        import types  # noqa: PLC0415
        from unittest import mock  # noqa: PLC0415

        sys.path.insert(0, str(settings.BASE_DIR / "coffee-machine"))
        try:
            import bridge  # noqa: PLC0415
        finally:
            sys.path.pop(0)

        class Gone(Exception):
            missing = True

        scans = []

        class Machine:
            def __init__(self, address):
                self.scan_seconds = 40

            async def connect(self):
                scans.append(self.scan_seconds)
                raise Gone("not found")

        machine = bridge.Bridge()
        machine.client = mock.Mock()
        module = types.SimpleNamespace(JuraBle=Machine)
        pauses = []
        for failures in range(1, bridge.ABSENT_AFTER + 2):
            with self.assertRaises(Gone) as caught:
                asyncio.run(machine.session(module))
            machine.count_absent(caught.exception)
            pauses.append(machine.reconnect_pause(failures))
        self.assertEqual(scans, [40] * bridge.ABSENT_AFTER + [bridge.ABSENT_SCAN_SECONDS])
        self.assertEqual(pauses[:2], list(bridge.RECONNECT_BACKOFF[1:3]))
        self.assertEqual(pauses[-1], bridge.ABSENT_PAUSE)
        # A pause and a scan keep the state fresh enough for the night that follows the machine.
        from dashboard import night  # noqa: PLC0415
        self.assertLess(bridge.ABSENT_PAUSE + bridge.ABSENT_SCAN_SECONDS + bridge.CONNECT_TIMEOUT,
                        night.BRIDGE_FRESH_SECONDS)

        machine.count_absent(RuntimeError("Operation already in progress"))  # the radio: the machine may be there
        self.assertEqual(machine.reconnect_pause(5), bridge.RECONNECT_BACKOFF[-1])
