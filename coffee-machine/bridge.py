"""Coffee machine <-> MQTT bridge: keeps one machine connected, publishes what it reports, runs the
brews it is asked for and locks its keys if manual brews are to be blocked. The MQTT contract is in
README.md - CoffeePy's mqtt-listener is one client of it, Home Assistant (ha.py) can be another.

Without a configured machine it does nothing but answer on MQTT ("disabled") - a device without a
coffee machine, or with one CoffeePy doesn't talk to, just has this container idle.

Configuration comes from the environment and is replaced by the retained `<prefix>/config` that
CoffeePy publishes (dashboard -> Coffee machine), so the same image runs with CoffeePy or on its own."""
import asyncio
import json
import logging
import os
import time
import uuid

import paho.mqtt.client as mqtt

import ha
import policy
from drivers import load, machine_class

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("coffee-machine")

MQTT_HOST = os.environ.get("MQTT_HOST", "localhost")
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))
MQTT_USER = os.environ.get("MQTT_USER") or None
MQTT_PASSWORD = os.environ.get("MQTT_PASSWORD") or None
MQTT_CLIENT_ID = os.environ.get("MQTT_CLIENT_ID", "coffee-machine-bridge")
PREFIX = os.environ.get("MACHINE_TOPIC", "coffeemachine")
HA_DISCOVERY = os.environ.get("HA_DISCOVERY", "false").lower() == "true"
HA_PREFIX = os.environ.get("HA_DISCOVERY_PREFIX", "homeassistant")
HA_BREW = os.environ.get("HA_BREW", "false").lower() == "true"
# A pretend machine whatever driver the config names (drivers/simulator.py) - for trying the kiosk
# without one in reach. Never set on a device in service.
SIMULATE = os.environ.get("MACHINE_SIMULATE", "false").lower() == "true"

PROGRESS_SECONDS = 1.0
# Idle - nothing brewing, nothing asked - the progress is read this seldom: every read goes over the Pi's own
# radio, whose UART garbles frames and sometimes sticks (2026-11-29). A command wakes the loop at once.
IDLE_PROGRESS_SECONDS = 3.0
ALERT_SECONDS = 5.0
COUNTER_SECONDS = 15 * 60
COUNTERS_AFTER_BREW = 5.0  # the machine counts a product a few seconds after it ended
RECONNECT_BACKOFF = (5, 10, 30, 60)
# Not found ABSENT_AFTER times in a row: switched off - looked for with short scans, every ABSENT_PAUSE. Every
# scan's start and stop is where the Pi's own radio sticks, and its advertising reports are what the UART garbles
# (2026-11-29: 40 s of every 100 s scanning all night). The night's "back on" waits up to one pause longer;
# a pause plus a scan stays well inside dashboard/night.py's BRIDGE_FRESH_SECONDS, which the attempts keep fresh.
ABSENT_AFTER = 3
ABSENT_PAUSE = 105
ABSENT_SCAN_SECONDS = 15
# A connect that hasn't finished by then never will: on 2026-11-23 one waited five hours for BlueZ (the
# machine removed from it, no scan running) - and the kiosk's machine stayed "not connected" all along.
# The driver's own scans take up to SCAN_ATTEMPTS x SCAN_SECONDS (40 s), a connect up to three tries.
CONNECT_TIMEOUT = 120.0
# How long before the radio's trouble a machine must have been gone to stay "off" through it, and for how long
# of that trouble: after it nobody knows, and the kiosk comes on (dashboard/night.py has the same number).
RADIO_GRACE_SECONDS = 600


def env_config() -> dict:
    return {
        "driver": os.environ.get("MACHINE_DRIVER", "none"),
        "address": os.environ.get("MACHINE_ADDRESS", ""),
        "block_manual": os.environ.get("BLOCK_MANUAL", "false").lower() == "true",
    }


class Bridge:
    def __init__(self):
        self.loop = None
        self.inbox = asyncio.Queue()
        self.wake = asyncio.Event()  # set by every message: the session's pause ends early
        self.absent = 0  # attempts in a row that found no machine at all
        self.missing_since = None  # the first of them - published only while the last attempt said so too
        self.radio_failing_since = None  # the first attempt in a row that failed otherwise
        self.config = env_config()
        self.config_changed = asyncio.Event()
        self.state = {"connected": False, "alerts": [], "blocking": [], "locked": False,
                      "progress": {"phase": "idle", "product": 0}, "error": ""}
        self.products = []
        self.counted = set()
        self.chain = None  # policy.BrewChain while n cups of one recipe run
        self.alerts_at = 0.0
        self.status = None
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=MQTT_CLIENT_ID, clean_session=True)
        if MQTT_USER:
            self.client.username_pw_set(MQTT_USER, MQTT_PASSWORD)
        self.client.will_set(f"{PREFIX}/status", "offline", qos=1, retain=True)
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message

    # --- MQTT (paho's thread: everything is handed to the asyncio loop) ----------------------
    def _on_connect(self, client, userdata, flags, reason, properties=None):
        log.info("MQTT connected (%s)", reason)
        client.subscribe([(f"{PREFIX}/config", 1), (f"{PREFIX}/cmd", 1)])
        if self.status:
            self.publish("status", self.status, retain=True, raw=True)

    def _on_message(self, client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8") or "{}")
        except (UnicodeDecodeError, ValueError):
            log.warning("ignoring non-JSON message on %s", msg.topic)
            return
        self.loop.call_soon_threadsafe(self.inbox.put_nowait, (msg.topic.rsplit("/", 1)[-1], payload))
        self.loop.call_soon_threadsafe(self.wake.set)

    def publish(self, topic, payload, retain=False, raw=False):
        self.client.publish(f"{PREFIX}/{topic}", payload if raw else json.dumps(payload), qos=1, retain=retain)

    def set_status(self, status):
        if status != self.status:
            self.status = status
            self.publish("status", status, retain=True, raw=True)

    def publish_state(self, **changes):
        # Since when a connection is gone: whoever is in line waits for it from then on (coffee/turns.py) - the
        # Pi's own radio loses it for seconds now and then.
        if "connected" in changes:
            if changes["connected"]:
                changes["lost_at"] = None
            elif self.state.get("connected"):
                changes["lost_at"] = time.time()
        new = {**self.state, **changes}
        if new != self.state or changes.get("force"):
            new.pop("force", None)
            self.state = new
            self.publish("state", {**new, **{k: self.config[k] for k in ("driver", "address", "block_manual")},
                                   "updated": time.time()}, retain=True)

    def event(self, event):
        cup = self.chain.cup(event.get("request_id")) if self.chain is not None else None
        if cup is not None:
            event = {**event, "cup": cup[0], "of": cup[1]}
        log.info("event %s", event)
        self.publish("event", {**event, "time": time.time()})

    # --- the inbox ------------------------------------------------------------------------------
    async def handle(self, machine):
        """Works through what arrived; returns when the inbox is empty."""
        while not self.inbox.empty():
            kind, payload = self.inbox.get_nowait()
            if kind == "config":
                new = {**env_config(), **{k: payload[k] for k in ("driver", "address", "block_manual") if k in payload}}
                if new != self.config:
                    log.info("config: %s", new)
                    changed_machine = (new["driver"], new["address"]) != (self.config["driver"], self.config["address"])
                    self.config = new
                    if changed_machine:
                        self.config_changed.set()
            elif kind == "cmd":
                await self.command(machine, payload)

    async def command(self, machine, cmd):
        action = cmd.get("action")
        request_id = cmd.get("id") or uuid.uuid4().hex
        if action == "scan":
            await self.scan(request_id)
        elif action == "refresh" and machine is not None and machine.connected:
            await self.read_counters(machine)
        elif action == "brew":
            await self.brew(machine, request_id, cmd)
        elif action == "stop":
            await self.stop(machine, request_id)
        elif action == "simulate" and machine is not None and hasattr(machine, "simulate"):
            machine.simulate(cmd.get("alerts") or [])

    async def scan(self, request_id):
        driver = "simulator" if SIMULATE else (self.config["driver"] if self.config["driver"] != "none" else "jura_ble")
        try:
            devices = await load(driver).scan()
            # A connected BlueFrog doesn't advertise - it would be missing from its own scan.
            if self.state["connected"] and not any(d["address"].upper() == self.config["address"].upper() for d in devices):
                devices.insert(0, {"address": self.config["address"], "name": "", "rssi": None,
                                   "article": self.state.get("article"), "model": self.state.get("model", ""),
                                   "connected": True})
            self.publish("scan", {"id": request_id, "devices": devices, "error": ""})
        except Exception as exc:  # noqa: BLE001 - reported to whoever asked
            log.warning("scan failed: %s", exc)
            self.publish("scan", {"id": request_id, "devices": [], "error": str(exc)})

    async def brew(self, machine, request_id, cmd):
        """One product, or - with `request_ids` - that many cups of it in a row (policy.BrewChain)."""
        source = cmd.get("source") or policy.SOURCE_APP
        product = int(cmd.get("product") or 0)
        ids = [str(i) for i in cmd.get("request_ids") or []] or [request_id]

        def fail(reason, **extra):
            for rid in ids:
                self.event({"type": "brew_failed", "request_id": rid, "source": source, "product": product,
                            "reason": reason, **extra})

        if source == "ha" and not HA_BREW:
            fail("brewing from Home Assistant is off")
        elif machine is None or not machine.connected:
            fail("disconnected")
        elif self.tracker.busy() or (self.chain is not None and not self.chain.over):
            fail("busy")
        elif self.state["blocking"]:
            fail("blocked", alerts=self.state["blocking"])
        else:
            chain = policy.BrewChain(ids, product, cmd.get("options"), source) if len(ids) > 1 else None
            if chain is not None:
                self.chain = chain  # before the first event, so it carries its cup number
            if not await self.start(machine, ids[0], product, cmd.get("options"), source):
                if chain is not None:
                    for action in chain.lost():
                        self.event({"type": "brew_failed", "request_id": action[1], "source": source,
                                    "product": product, "reason": "previous cup failed"})

    async def stop(self, machine, request_id):
        """The cups of a chain that haven't started aren't made. The one that runs is stopped at the machine:
        nothing sent over Bluetooth does that, a key does - and they are unlocked while it brews (session)."""
        chain = self.chain
        if chain is None or request_id not in chain.ids:
            return  # over already, or someone else's
        for _fail, rid, reason in chain.stop():
            self.event({"type": "brew_failed", "request_id": rid, "source": chain.source, "product": chain.product,
                        "reason": reason})

    async def start(self, machine, request_id, product, options, source) -> bool:
        try:
            await machine.brew(product, options)
        except Exception as exc:  # noqa: BLE001 - reported to whoever asked
            self.event({"type": "brew_failed", "request_id": request_id, "source": source, "product": product,
                        "reason": str(exc)})
            return False
        self.tracker.expect(request_id, product, time.monotonic(), source=source)
        return True

    async def advance_chain(self, machine, events, prog, now):
        """The next cup of a chain, once the machine is ready again - or the rest given up."""
        chain = self.chain
        if chain is None or chain.over:
            return
        ready = "coffee_ready" in self.state["alerts"] and self.alerts_at > (chain.done_at or now) + policy.READY_PAUSE
        for action in chain.step(events, self.tracker.busy(), policy.at_rest(prog.get("phase", "")), ready,
                                 bool(self.state["blocking"]), now):
            if action[0] == "start":
                await self.start(machine, action[1], chain.product, chain.options, chain.source)
            else:
                self.event({"type": "brew_failed", "request_id": action[1], "source": chain.source,
                            "product": chain.product, "reason": action[2]})

    # --- the machine ------------------------------------------------------------------------------
    async def read_counters(self, machine):
        try:
            counters = await machine.counters()
        except Exception as exc:  # noqa: BLE001 - next round
            log.warning("counters: %s", exc)
            return
        self.publish("counters", {**counters, "taken": time.time()}, retain=True)
        counted = {c for c, n in counters["products"].items() if n}
        if counted - self.counted:
            self.counted |= counted
            await self.publish_products(machine)

    async def publish_products(self, machine):
        self.products = machine.products(self.counted)
        self.publish("products", {"article": machine.article, "model": self.state.get("model", ""),
                                  "products": self.products}, retain=True)
        if HA_DISCOVERY:
            for topic, payload in ha.configs(PREFIX, HA_PREFIX, {**self.state, "address": self.config["address"]},
                                             self.products, HA_BREW):
                self.client.publish(topic, payload, qos=1, retain=True)

    async def session(self, mod):
        machine = machine_class(mod)(self.config["address"])
        if self.absent >= ABSENT_AFTER:
            machine.scan_seconds = ABSENT_SCAN_SECONDS  # a switched-on machine advertises its key within seconds
        self.tracker = policy.BrewTracker()
        try:
            await asyncio.wait_for(machine.connect(), CONNECT_TIMEOUT)
        except Exception as exc:  # noqa: BLE001 - retried with a backoff
            if isinstance(exc, TimeoutError):
                exc = TimeoutError(f"no connection within {CONNECT_TIMEOUT:.0f} s")
            # Not found by a scan: switched off (by hand, or its own timer after an hour or two) - since when, for
            # the kiosk's night (dashboard/night.py). Any other failure is the radio's, and says nothing about the
            # machine: kept, so that an off machine is dark again at the next "not found" - but not published, so
            # that a radio stuck for minutes doesn't put the kiosk out under a machine that is on (2026-12-26:
            # one "not found", then BlueZ's "Operation already in progress" every minute, dark after five).
            # A machine that was off long before the radio's trouble began stays off through its first minutes
            # though: the kiosk came on at every hiccup of the Pi's radio, the machine off for hours (2026-12-29).
            missing = getattr(exc, "missing", False)
            now = time.time()
            if missing:
                self.missing_since = self.missing_since or now
                self.radio_failing_since = None
            else:
                self.radio_failing_since = self.radio_failing_since or now
                missing = bool(self.missing_since and self.missing_since < self.radio_failing_since - RADIO_GRACE_SECONDS
                               and now - self.radio_failing_since < RADIO_GRACE_SECONDS)
            # force: published - "updated" anew - at every attempt, the app's sign that the bridge still looks
            # (its last will says "offline" just like a machine that isn't connected).
            self.publish_state(connected=False, error=str(exc), force=True,
                               missing_since=self.missing_since if missing else None)
            self.set_status("offline")
            raise
        try:
            about = await machine.about()
            from py_jura import machines as known  # noqa: PLC0415
            self.missing_since = self.radio_failing_since = None
            self.publish_state(connected=True, ready=False, error="", missing_since=None, article=machine.article, firmware=about["firmware"],
                               bluefrog=about["bluefrog"], model=known.ARTICLE_NAMES.get(machine.article, ""))
            self.set_status("online")
            await self.publish_products(machine)
            loop = asyncio.get_running_loop()
            started = loop.time()
            # The messages first: reading the counters takes the machine ~20 s (three statistics).
            next_alerts, next_counters = 0.0, loop.time() + ALERT_SECONDS
            counters_due = None
            lock_sent = -policy.RELOCK_SECONDS
            released = False  # the keys unlocked for the product that runs
            readiness = policy.Readiness(time.monotonic())
            while machine.connected and not self.config_changed.is_set():
                await self.handle(machine)
                now = loop.time()
                prog = await machine.progress()
                events = self.tracker.update(prog, time.monotonic())
                for event in events:
                    self.event(event)
                    if event["type"] == "brew_done":
                        counters_due = now + COUNTERS_AFTER_BREW
                await self.advance_chain(machine, events, prog, time.monotonic())
                public = {k: v for k, v in prog.items() if k != "state"}
                # Free while the machine makes something, so whoever stands there can stop it - it takes no second
                # product meanwhile. Locked again right after: between two cups of a chain, too.
                if released != (self.tracker.current is not None):
                    released = not released
                    next_alerts, lock_sent = 0.0, -policy.RELOCK_SECONDS
                if now >= next_alerts:
                    alerts = await machine.alerts()
                    keys = [a["key"] for a in alerts]
                    decision = policy.needs_lock(self.config["block_manual"] and not released, keys, lock_sent, now)
                    if decision and not policy.at_rest(public.get("phase", "idle")):
                        decision = None  # never in the middle of something: a cleaning asks for its next key
                    if decision is not None:
                        await machine.lock(decision)
                        lock_sent = now
                    self.publish_state(progress=public, alerts=keys, locked="lockedkeys" in keys,
                                       blocking=[a["key"] for a in alerts if a["blocking"]])
                    self.alerts_at = time.monotonic()
                    self.publish_state(ready=readiness.update(public.get("phase", ""), keys, time.monotonic()))
                    next_alerts = now + ALERT_SECONDS
                elif not policy.at_rest(public.get("phase", "")):
                    self.publish_state(progress=public, ready=readiness.update(public["phase"], [], time.monotonic()))
                else:
                    self.publish_state(progress=public)
                if now >= next_counters or (counters_due is not None and now >= counters_due):
                    await self.read_counters(machine)
                    next_counters, counters_due = now + COUNTER_SECONDS, None
                busy = (self.tracker.busy() or not policy.at_rest(public.get("phase", "idle"))
                        or (self.chain is not None and not self.chain.over) or counters_due is not None)
                await self.pause(PROGRESS_SECONDS if busy else IDLE_PROGRESS_SECONDS)
            # Ended without an exception: the link went (BlueZ said so) - said here, or it left no trace at all.
            log.info("session ended after %.0f s: %s", loop.time() - started,
                     "config changed" if self.config_changed.is_set() else "connection lost")
        finally:
            for event in self.tracker.lost():
                self.event(event)
            if self.chain is not None:
                for _start, request_id, reason in self.chain.lost():
                    self.event({"type": "brew_failed", "request_id": request_id, "source": self.chain.source,
                                "product": self.chain.product, "reason": reason})
            # A lock the machine no longer needs goes with the session; one that is still wanted
            # stays - the machine drops it by itself shortly after the connection (~40 s).
            if machine.connected and self.state.get("locked") and not self.config["block_manual"]:
                try:
                    await machine.lock(False)
                except Exception as exc:  # noqa: BLE001 - it drops by itself
                    log.info("unlock on the way out: %s", exc)
            await machine.disconnect()
            self.publish_state(connected=False, progress={"phase": "idle", "product": 0})

    async def run(self):
        self.loop = asyncio.get_running_loop()
        self.tracker = policy.BrewTracker()
        while True:
            try:
                self.client.connect(MQTT_HOST, MQTT_PORT, keepalive=30)
                break
            except OSError as exc:
                log.warning("MQTT connect failed: %s - retrying in 5s", exc)
                await asyncio.sleep(5)
        self.client.loop_start()
        failures = 0
        while True:
            self.config_changed.clear()
            await self.handle(None)
            if self.config["driver"] == "none" or not self.config["address"]:
                self.set_status("disabled")
                self.publish_state(connected=False, error="", force=True)
                await self._idle(None)
                continue
            try:
                await self.session(load("simulator" if SIMULATE else self.config["driver"]))
                failures = self.absent = 0
            except Exception as exc:  # noqa: BLE001 - logged, retried
                log.warning("machine session ended: %s", str(exc) or type(exc).__name__)  # a timeout says nothing itself
                failures += 1
                self.count_absent(exc)
            self.set_status("offline")
            if self.config_changed.is_set():
                self.absent = 0  # another machine, maybe: looked for in full
            else:
                await self._idle(self.reconnect_pause(failures))

    def count_absent(self, exc):
        # Seen without its key, or the radio failed: there after all, looked for in full again.
        self.absent = self.absent + 1 if getattr(exc, "missing", False) else 0

    def reconnect_pause(self, failures):
        if self.absent >= ABSENT_AFTER:
            return ABSENT_PAUSE
        return RECONNECT_BACKOFF[min(failures, len(RECONNECT_BACKOFF) - 1)]

    async def pause(self, seconds):
        """Sleeps `seconds`, or until a message arrives."""
        self.wake.clear()
        if not self.inbox.empty():
            return
        try:
            await asyncio.wait_for(self.wake.wait(), seconds)
        except TimeoutError:
            pass

    async def _idle(self, seconds):
        """Waits for a config change (or `seconds`), answering commands meanwhile."""
        deadline = None if seconds is None else self.loop.time() + seconds
        while not self.config_changed.is_set() and (deadline is None or self.loop.time() < deadline):
            await self.handle(None)
            await asyncio.sleep(0.5)


if __name__ == "__main__":
    asyncio.run(Bridge().run())
