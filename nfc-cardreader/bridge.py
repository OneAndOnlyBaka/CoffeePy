import json
import logging
import os
import threading
import time

import paho.mqtt.client as mqtt
from smartcard.CardMonitoring import CardMonitor, CardObserver
from smartcard.Exceptions import CardConnectionException, NoCardException
from smartcard.scard import (SCARD_CTL_CODE, SCARD_LEAVE_CARD, SCARD_PROTOCOL_UNDEFINED, SCARD_SCOPE_USER,
                             SCARD_SHARE_DIRECT, SCardConnect, SCardControl, SCardDisconnect,
                             SCardEstablishContext, SCardGetErrorMessage, SCardReleaseContext)
from smartcard.System import readers
from smartcard.util import toHexString

from usb_reset import find_reader

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("acr122u-mqtt")

MQTT_HOST = os.environ.get("MQTT_HOST", "localhost")
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))
MQTT_USER = os.environ.get("MQTT_USER")
MQTT_PASSWORD = os.environ.get("MQTT_PASSWORD")
MQTT_TOPIC = os.environ.get("MQTT_TOPIC", "nfc/acr122u")
MQTT_CLIENT_ID = os.environ.get("MQTT_CLIENT_ID", "acr122u-bridge")
MQTT_TLS = os.environ.get("MQTT_TLS", "false").lower() == "true"
MQTT_QOS = int(os.environ.get("MQTT_QOS", "0"))
MQTT_RETAIN = os.environ.get("MQTT_RETAIN", "false").lower() == "true"

# ACS proprietary "Get Data" APDU that returns the card UID
GET_UID_APDU = [0xFF, 0xCA, 0x00, 0x00, 0x00]

# ACR122U "Direct Transmit" pseudo-APDU wrapping a PN532 InListPassiveTarget
# command (106 kbps type A). Response carries ATQA/SAK in addition to the UID.
DIRECT_TRANSMIT_INLIST_PASSIVE_TARGET = [0xFF, 0x00, 0x00, 0x00, 0x04, 0xD4, 0x4A, 0x01, 0x00]

# RID registered to the PC/SC Workgroup; precedes the "standard" and "card
# name" bytes in the historical bytes of every PC/SC contactless-card ATR
# (PC/SC Part 3 Supplement). Searching for it is more robust than fixed byte
# offsets since vendors prepend a variable number of proprietary TLV bytes.
PCSC_RID = (0xA0, 0x00, 0x00, 0x03, 0x06)

# Subset of the PC/SC Part 3 "card name" registry (2 bytes, big-endian) that
# follows the RID in the ATR historical bytes.
CARD_NAME_MAP = {
    0x0001: "MIFARE Classic 1K",
    0x0002: "MIFARE Classic 4K",
    0x0003: "MIFARE Ultralight",
    0x0004: "SLE55R_XXXX",
    0x0006: "SRI512",
    0x0007: "SRIX4K",
    0x0017: "PicoPass 2K",
    0x0019: "PicoPass 16K",
    0x0020: "I-Code UID",
    0x0021: "I-Code EPC",
    0x0027: "MIFARE Mini",
    0x0028: "MIFARE Plus SL1 2K",
    0x0029: "MIFARE Plus SL1 4K",
    0x002A: "MIFARE Plus SL2 2K",
    0x002B: "MIFARE Plus SL2 4K",
    0x002F: "FeliCa 212K",
    0x0030: "FeliCa 424K",
    0x0031: "MIFARE DESFire",
    0x0032: "MIFARE DESFire EV1 2K",
    0x0033: "MIFARE DESFire EV1 4K",
    0x0034: "MIFARE DESFire EV1 8K",
    0x003A: "my-d move NFC",
    0x003D: "MIFARE DESFire Light",
}

# NFC Forum URI RTD abbreviation codes for well-known URI records.
NDEF_URI_PREFIXES = {
    0x00: "",
    0x01: "http://www.",
    0x02: "https://www.",
    0x03: "http://",
    0x04: "https://",
    0x05: "tel:",
    0x06: "mailto:",
    0x07: "ftp://anonymous:anonymous@",
    0x08: "ftp://ftp.",
    0x09: "ftps://",
    0x0A: "sftp://",
    0x0B: "smb://",
    0x0C: "nfs://",
    0x0D: "ftp://",
    0x0E: "dav://",
    0x0F: "news:",
    0x10: "telnet://",
    0x11: "imap:",
    0x12: "rtsp://",
    0x13: "urn:",
    0x14: "pop:",
    0x15: "sip:",
    0x16: "sips:",
    0x17: "tftp:",
    0x18: "btspp://",
    0x19: "btl2cap://",
    0x1A: "btgoep://",
    0x1B: "tcpobex://",
    0x1C: "irdaobex://",
    0x1D: "file://",
    0x1E: "urn:epc:id:",
    0x1F: "urn:epc:tag:",
    0x20: "urn:epc:pat:",
    0x21: "urn:epc:raw:",
    0x22: "urn:epc:",
    0x23: "urn:nfc:",
}


def decode_atr_card_type(atr_bytes):
    atr = tuple(atr_bytes)
    for i in range(len(atr) - len(PCSC_RID) - 2):
        if atr[i:i + len(PCSC_RID)] == PCSC_RID:
            card_name = (atr[i + len(PCSC_RID) + 1] << 8) | atr[i + len(PCSC_RID) + 2]
            return CARD_NAME_MAP.get(card_name, f"Unknown (0x{card_name:04X})")
    return None


def get_atqa_sak(conn):
    try:
        data, sw1, sw2 = conn.transmit(DIRECT_TRANSMIT_INLIST_PASSIVE_TARGET)
    except CardConnectionException as exc:
        log.debug("Direct Transmit (ATQA/SAK) failed: %s", exc)
        return None
    if (sw1, sw2) != (0x90, 0x00):
        return None
    if len(data) < 7 or data[0] != 0xD5 or data[1] != 0x4B or data[2] < 1:
        return None
    return {
        "atqa": toHexString(data[4:6]).replace(" ", ""),
        "sak": f"{data[6]:02X}",
    }


def parse_ndef_message(data):
    records = []
    i = 0
    while i < len(data):
        flags = data[i]
        tnf = flags & 0x07
        short_record = bool(flags & 0x10)
        id_present = bool(flags & 0x08)
        i += 1

        type_len = data[i]
        i += 1

        if short_record:
            payload_len = data[i]
            i += 1
        else:
            payload_len = int.from_bytes(data[i:i + 4], "big")
            i += 4

        id_len = 0
        if id_present:
            id_len = data[i]
            i += 1

        rec_type = data[i:i + type_len]
        i += type_len
        if id_present:
            i += id_len

        payload = data[i:i + payload_len]
        i += payload_len

        record = {"type": rec_type.decode("ascii", errors="replace")}
        if tnf == 0x01 and rec_type == b"T" and payload:
            lang_len = payload[0] & 0x3F
            record["text"] = payload[1 + lang_len:].decode("utf-8", errors="replace")
        elif tnf == 0x01 and rec_type == b"U" and payload:
            prefix = NDEF_URI_PREFIXES.get(payload[0], "")
            record["uri"] = prefix + payload[1:].decode("utf-8", errors="replace")
        else:
            record["payload_hex"] = payload.hex()
        records.append(record)

        if flags & 0x40:  # ME (message end) bit
            break
    return records


def read_pages_pcsc(conn):
    """Four pages (16 bytes) of a Type 2 tag from `page` on, through the reader's own read
    pseudo-APDU - or None where the tag ends or the card doesn't do simple block reads."""
    def read(page):
        chunk = b""
        for offset in range(4):
            try:
                data, sw1, sw2 = conn.transmit([0xFF, 0xB0, 0x00, page + offset, 0x04])
            except CardConnectionException:
                break
            if (sw1, sw2) != (0x90, 0x00):
                break
            chunk += bytes(data)
        return chunk or None
    return read


def read_ndef(read_pages, start_page=4, max_pages=60):
    pages = []
    for page in range(start_page, start_page + max_pages, 4):
        chunk = read_pages(page)
        if not chunk:
            break
        pages.append(chunk)
        if len(chunk) < 16:
            break
    memory = b"".join(pages)

    idx = memory.find(b"\x03")
    if idx == -1:
        return None
    length = memory[idx + 1]
    if length == 0xFF:
        if idx + 4 > len(memory):
            return None
        length = int.from_bytes(memory[idx + 2:idx + 4], "big")
        ndef_start = idx + 4
    else:
        ndef_start = idx + 2

    ndef_bytes = memory[ndef_start:ndef_start + length]
    if not ndef_bytes:
        return None
    try:
        return parse_ndef_message(ndef_bytes)
    except IndexError:
        log.debug("Could not parse NDEF message (malformed/truncated)")
        return None


class MqttPublisher:
    def __init__(self):
        # Tracks the *reader's* last known state (set by main()'s presence loop, not by
        # MQTT connect/disconnect) so a broker reconnect republishes reality instead of
        # blindly claiming "online" again - see _on_connect.
        self._last_status = False
        self.client = mqtt.Client(client_id=MQTT_CLIENT_ID, clean_session=True)
        if MQTT_USER:
            self.client.username_pw_set(MQTT_USER, MQTT_PASSWORD)
        if MQTT_TLS:
            self.client.tls_set()
        self.client.will_set(f"{MQTT_TOPIC}/status", payload="offline", qos=1, retain=True)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self._connect()

    def _connect(self):
        while True:
            try:
                log.info("Connecting to MQTT broker %s:%s", MQTT_HOST, MQTT_PORT)
                self.client.connect(MQTT_HOST, MQTT_PORT, keepalive=30)
                self.client.loop_start()
                return
            except OSError as exc:
                log.warning("MQTT connect failed: %s - retrying in 5s", exc)
                time.sleep(5)

    def _on_connect(self, client, userdata, flags, rc):
        log.info("MQTT connected (rc=%s)", rc)
        self.publish_status(self._last_status)

    def _on_disconnect(self, client, userdata, rc):
        log.warning("MQTT disconnected (rc=%s)", rc)

    def publish_status(self, is_online):
        """The retained `<TOPIC>/status` message - driven by whether the PC/SC reader is
        actually present (see main()'s presence loop), not merely whether this process's
        MQTT connection happens to be up. The two used to be conflated: status was only
        ever set to "online" once, right after the MQTT connect, and the last-will
        "offline" only fired if *that* connection dropped - so unplugging the reader
        while MQTT stayed up left the retained topic stuck on "online" forever."""
        self._last_status = is_online
        self.client.publish(
            f"{MQTT_TOPIC}/status", "online" if is_online else "offline", qos=1, retain=True
        )

    def publish_event(
        self,
        event,
        uid=None,
        atr=None,
        reader=None,
        card_type=None,
        atqa=None,
        sak=None,
        ndef=None,
        dwell_time_ms=None,
    ):
        payload = {
            "event": event,
            "uid": uid,
            "uid_length": len(uid) // 2 if uid else None,
            "atr": atr,
            "card_type": card_type,
            "atqa": atqa,
            "sak": sak,
            "ndef": ndef,
            "dwell_time_ms": dwell_time_ms,
            "reader": reader,
            "timestamp": time.time(),
        }
        self.client.publish(MQTT_TOPIC, json.dumps(payload), qos=MQTT_QOS, retain=MQTT_RETAIN)
        log.info("Published: %s", payload)


class TagObserver(CardObserver):
    def __init__(self, publisher: MqttPublisher):
        self.publisher = publisher
        self._insert_times = {}

    @staticmethod
    def _card_key(card):
        return str(card.reader)

    def update(self, observable, actions):
        added, removed = actions
        for card in added:
            try:
                conn = card.createConnection()
                conn.connect()
                atr_bytes = conn.getATR()
                atr = toHexString(atr_bytes)
                card_type = decode_atr_card_type(atr_bytes)

                data, sw1, sw2 = conn.transmit(GET_UID_APDU)
                if (sw1, sw2) == (0x90, 0x00):
                    uid = toHexString(data).replace(" ", "")
                else:
                    uid = None
                    log.warning("GET UID failed sw=%02X%02X", sw1, sw2)

                atqa_sak = get_atqa_sak(conn) or {}
                ndef = read_ndef(read_pages_pcsc(conn))

                self._insert_times[self._card_key(card)] = time.time()

                self.publisher.publish_event(
                    "card_inserted",
                    uid=uid,
                    atr=atr,
                    reader=str(card.reader),
                    card_type=card_type,
                    atqa=atqa_sak.get("atqa"),
                    sak=atqa_sak.get("sak"),
                    ndef=ndef,
                )
            except (NoCardException, CardConnectionException) as exc:
                log.warning("Could not read card: %s", exc)
        for card in removed:
            insert_time = self._insert_times.pop(self._card_key(card), None)
            dwell_time_ms = int((time.time() - insert_time) * 1000) if insert_time else None
            self.publisher.publish_event(
                "card_removed", reader=str(card.reader), dwell_time_ms=dwell_time_ms
            )


READER_POLL_INTERVAL_SECONDS = 3
# The reader beeps on every card it detects unless told not to (ACR122U API 6.7). Not a
# setting it keeps: a power cut of the reader turns the beep back on, so it is sent at the
# start of every reader session.
READER_BEEP = os.environ.get("READER_BEEP", "0") == "1"
SET_BUZZER_ON_DETECTION = [0xFF, 0x00, 0x52, 0xFF if READER_BEEP else 0x00, 0x00]

# The red LED is the firmware's: it lights it while it polls for cards by itself, and puts it
# back on within a second of any command that switched it off (measured, firmware ACR122U216).
# So for a dark reader the firmware's polling is switched off (PICC operating parameter, API
# 6.5: bit 7) and the bridge asks the PN532 for a card itself - which pcscd then never sees,
# so this way round there is no CardMonitor, no ATR, and the beep is the bridge's too.
READER_LED = os.environ.get("READER_LED", "0") == "1"
PICC_POLLING_ON, PICC_POLLING_OFF = 0xFF, 0x7F
LEDS_OFF = [0xFF, 0x00, 0x40, 0x0C, 0x04, 0x00, 0x00, 0x00, 0x00]
# LEDs as they are, the buzzer for one T1 of 100ms.
BEEP_ONCE = [0xFF, 0x00, 0x40, 0x00, 0x04, 0x01, 0x00, 0x01, 0x01]
SELF_POLL_INTERVAL_SECONDS = 0.2
# A card that is still there doesn't answer every poll: one that was just selected takes the
# next request as an error and only answers the one after it. Gone is what stays silent longer.
REMOVED_AFTER_MISSES = 3

# What the SAK alone says for certain - the rest of the registry needs the ATR pcscd builds.
SAK_CARD_TYPES = {
    0x00: "MIFARE Ultralight",
    0x08: "MIFARE Classic 1K",
    0x09: "MIFARE Mini",
    0x18: "MIFARE Classic 4K",
}


# A poll takes ~25ms, a stuck reader holds the call for half a minute up to ten (libccid's timeouts).
STUCK_SECONDS = 45
# Answers that are none, in a row (5s): a card lying there spoils every other one at most.
NO_ANSWER_LIMIT = 25


class ReaderError(Exception):
    pass


class ReaderStuck(Exception):
    """The reader is plugged in but doesn't work, and asking again won't change that."""


class Watchdog:
    """Ends the process once nothing called alive() for STUCK_SECONDS - from a thread of its own, because a
    stuck reader blocks the main one inside pcscd. The container then starts again and entrypoint.sh resets
    the reader's USB port; until a reader works again the broker says "offline" (the last will), and the
    kiosk that there is no card reader. On 2026-12-11 the bridge said "online" for four hours instead."""

    def __init__(self, seconds=STUCK_SECONDS, end=lambda: os._exit(3)):
        self.seconds, self.end = seconds, end
        self.alive()

    def alive(self):
        self.last = time.monotonic()

    def check(self):
        if time.monotonic() - self.last > self.seconds:
            log.error("Reader stuck for %ss - restarting to reset its USB port", self.seconds)
            self.end()

    def run(self):
        while True:
            time.sleep(1)
            self.check()

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()


class Reader:
    """The reader itself rather than a card on it: the PC/SC escape channel, which needs no
    card - why libccid's ifdDriverOptions 0x0001 is set in the Dockerfile. Linux's CCID
    driver takes the escape as SCARD_CTL_CODE(1), not the 3500 the ACS manual gives for
    Windows."""

    def __init__(self, name):
        self.name = name
        self.no_answers = 0
        hr, self.context = SCardEstablishContext(SCARD_SCOPE_USER)
        if hr != 0:
            raise ReaderError(f"no PC/SC context: {SCardGetErrorMessage(hr)}")
        hr, self.handle, _ = SCardConnect(self.context, name, SCARD_SHARE_DIRECT, SCARD_PROTOCOL_UNDEFINED)
        if hr != 0:
            SCardReleaseContext(self.context)
            raise ReaderError(f"cannot connect: {SCardGetErrorMessage(hr)}")

    def escape(self, command):
        hr, response = SCardControl(self.handle, SCARD_CTL_CODE(1), command)
        if hr != 0:
            raise ReaderError(SCardGetErrorMessage(hr))
        return list(response)

    def pn532(self, command):
        """One PN532 command through "Direct Transmit" (API 6.1); its answer without the
        D5/code header and the reader's 90 00, or None if it is no answer to that command."""
        response = self.escape([0xFF, 0x00, 0x00, 0x00, len(command)] + command)
        if len(response) < 4 or response[0] != 0xD5 or response[1] != command[1] + 1 or response[-2:] != [0x90, 0x00]:
            return None
        return response[2:-2]

    def close(self):
        SCardDisconnect(self.handle, SCARD_LEAVE_CARD)
        SCardReleaseContext(self.context)


def configure_reader(reader):
    """Sends the reader its settings; True if it is dark now and leaves the polling to the
    bridge. A reader that refuses them still reads cards the firmware's way; one that doesn't
    answer at all is stuck (ReaderError) and wouldn't."""
    response = reader.escape(SET_BUZZER_ON_DETECTION)
    if response[:2] == [0x90, 0x00]:
        log.info("Reader beep on card detection: %s", "on" if READER_BEEP else "off")
    else:
        log.warning("Reader did not take the beep setting: %s", toHexString(response))

    # Also sent to switch it back on: the reader keeps the parameter while it has power,
    # a container that restarts with READER_LED=1 finds it as the last one left it.
    polling = PICC_POLLING_ON if READER_LED else PICC_POLLING_OFF
    response = reader.escape([0xFF, 0x00, 0x51, polling, 0x00])
    if response != [0x90, polling]:
        log.warning("Reader did not take the polling setting: %s", toHexString(response))
        return False
    if READER_LED:
        return False
    response = reader.escape(LEDS_OFF)
    if response[:1] != [0x90]:
        log.warning("Reader did not switch its LEDs off: %s", toHexString(response))
    log.info("Reader LED: off - the bridge polls for cards itself")
    return True


def list_target(reader):
    """Asks the PN532 for one ISO 14443 type A card in the field (InListPassiveTarget) -
    None without one, which it says within ~25ms."""
    answer = reader.pn532([0xD4, 0x4A, 0x01, 0x00])
    reader.no_answers = 0 if answer else reader.no_answers + 1
    if reader.no_answers >= NO_ANSWER_LIMIT:
        raise ReaderError("no answer to the search for cards")
    # targets, target number, ATQA (2), SAK, UID length, UID
    if not answer or answer[0] < 1 or len(answer) < 6 or len(answer) < 6 + answer[5]:
        return None
    sak = answer[4]
    return {
        "uid": bytes(answer[6:6 + answer[5]]).hex().upper(),
        "atqa": bytes(answer[2:4]).hex().upper(),
        "sak": f"{sak:02X}",
        "card_type": SAK_CARD_TYPES.get(sak),
        "type2": sak == 0x00,
    }


def read_pages_pn532(reader):
    """read_pages_pcsc's counterpart for a card the bridge selected itself: a Type 2 READ
    (0x30) through InDataExchange, which answers with four pages at once."""
    def read(page):
        try:
            answer = reader.pn532([0xD4, 0x40, 0x01, 0x30, page])
        except ReaderError:
            return None
        if not answer or answer[0] != 0x00:
            return None
        return bytes(answer[1:17]) or None
    return read


def poll_cards(publisher, reader, watchdog):
    """The dark reader's card loop, until the reader stops answering (ReaderError)."""
    card, since, misses = None, None, 0

    def removed():
        publisher.publish_event("card_removed", reader=reader.name,
                                dwell_time_ms=int((time.time() - since) * 1000))

    while True:
        target = list_target(reader)
        watchdog.alive()
        if target and target["uid"] != card:
            if card:
                removed()
            card, since, misses = target["uid"], time.time(), 0
            if READER_BEEP:
                reader.escape(BEEP_ONCE)
            ndef = read_ndef(read_pages_pn532(reader)) if target["type2"] else None
            publisher.publish_event("card_inserted", uid=card, reader=reader.name, card_type=target["card_type"],
                                    atqa=target["atqa"], sak=target["sak"], ndef=ndef)
        elif target:
            misses = 0
        elif card:
            misses += 1
            if misses >= REMOVED_AFTER_MISSES:
                removed()
                card = None
        log.debug("poll: %s", target["uid"] if target else "-")
        time.sleep(SELF_POLL_INTERVAL_SECONDS)


def _list_readers():
    """readers() wrapped so a flaky pcscd right after a USB change (a brief
    SCardListReaders error) doesn't take the whole bridge down with it - treated the
    same as "no reader right now", which the caller already retries."""
    try:
        return readers()
    except Exception as exc:  # noqa: BLE001 - PCSC layer, exact exception types vary
        log.warning("Error listing PC/SC readers: %s", exc)
        return []


def wait_for_reader(watchdog):
    """Until pcscd has a reader. None plugged in is fine for as long as it takes; one that is on the bus
    but not in pcscd's list is stuck, and the watchdog's time runs."""
    while True:
        found = _list_readers()
        if found:
            log.info("Found reader(s): %s", found)
            return found
        if find_reader() is None:
            watchdog.alive()
        log.info("No PC/SC reader found yet, retrying in %ss...", READER_POLL_INTERVAL_SECONDS)
        time.sleep(READER_POLL_INTERVAL_SECONDS)


def run_session(publisher, watchdog):
    """Covers one reader-attached session: builds a fresh CardMonitor/TagObserver and
    polls reader presence *from this thread* until the reader disappears, then tears
    down and returns so main() can wait for it to come back.

    Deliberately doesn't just trust CardMonitor's own background thread to notice a
    reader going away - pyscard's underlying SCardGetStatusChange call can end up wedged
    after a raw USB unplug depending on version/platform, and an uncaught exception in
    that background thread would otherwise just silently kill it (Python doesn't crash
    the process for an exception in a non-main thread), leaving the bridge looking
    "up" forever with no way to ever see another card again. Polling readers() directly
    from here, each iteration, is an independent liveness check that doesn't depend on
    that thread staying healthy."""
    try:
        reader = Reader(str(_list_readers()[0]))
    except IndexError:
        return  # gone again
    except ReaderError as exc:
        raise ReaderStuck(exc) from exc
    try:
        dark = configure_reader(reader)
    except ReaderError as exc:
        reader.close()
        if find_reader() is None:
            return  # unplugged meanwhile
        raise ReaderStuck(exc) from exc
    watchdog.alive()
    if dark:
        publisher.publish_status(True)
        log.info("Polling for NFC tags, publishing to topic '%s' ...", MQTT_TOPIC)
        try:
            poll_cards(publisher, reader, watchdog)
        except ReaderError as exc:
            log.warning("Reader stopped answering (%s) - waiting for it to come back", exc)
            publisher.publish_status(False)  # first: closing a stuck reader can take a while
            # wait_for_reader may still find it listed (a pcscd stuck on an unplugged
            # reader, see entrypoint.sh): not a loop without a pause.
            time.sleep(READER_POLL_INTERVAL_SECONDS)
        finally:
            reader.close()
            publisher.publish_status(False)
        return
    reader.close()

    observer = TagObserver(publisher)
    monitor = CardMonitor()
    monitor.addObserver(observer)
    publisher.publish_status(True)
    log.info("Listening for NFC tags, publishing to topic '%s' ...", MQTT_TOPIC)
    try:
        while _list_readers():
            watchdog.alive()
            time.sleep(READER_POLL_INTERVAL_SECONDS)
        log.warning("Reader disappeared - waiting for it to come back")
    finally:
        monitor.deleteObserver(observer)
        publisher.publish_status(False)


def main():
    publisher = MqttPublisher()
    watchdog = Watchdog()
    watchdog.start()
    try:
        while True:
            wait_for_reader(watchdog)
            run_session(publisher, watchdog)
    except KeyboardInterrupt:
        pass
    except ReaderStuck as exc:
        log.error("Reader does not answer (%s) - restarting to reset its USB port", exc)
        watchdog.end()


if __name__ == "__main__":
    main()
