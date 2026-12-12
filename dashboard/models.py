import datetime

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy


class AccountSecurity(models.Model):
    """Per dashboard user: whether the next login has to set a new password first - asked
    for by an admin who set up the account or its password (dashboard.middleware)."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="security")
    must_change_password = models.BooleanField(default=False)

    @classmethod
    def for_user(cls, user):
        return cls.objects.get_or_create(user=user)[0]


# The hard limits of what the policy page accepts - beyond them a setting stops making
# sense (a 3-character minimum) or turns against its users (a 100-character one). Nothing
# past MAX_PASSWORD_LENGTH is accepted as a password at all: longer is no safer, only a way
# to make the server hash megabytes.
MAX_PASSWORD_LENGTH = 128
POLICY_LIMITS = {
    "min_length": (8, 64),
    "min_kinds": (1, 4),
    "passphrase_length": (0, 128),  # 0: no passphrase rule
    "passphrase_kinds": (1, 4),
    "lock_after_failures": (3, 20),
    "lock_minutes": (1, 1440),
    "idle_logout_minutes": (5, 480),
}


class PasswordPolicy(models.Model):
    """The rules for dashboard logins (dashboard/security.py), set on the dashboard's
    "Login & passwords" page. One row; the defaults follow the BSI's recommendation:
    12+ characters from three kinds, or a passphrase of 20+ from two."""

    min_length = models.PositiveSmallIntegerField(default=12)
    min_kinds = models.PositiveSmallIntegerField(default=3)
    passphrase_length = models.PositiveSmallIntegerField(default=20)
    passphrase_kinds = models.PositiveSmallIntegerField(default=2)
    lock_after_failures = models.PositiveSmallIntegerField(default=5)
    lock_minutes = models.PositiveSmallIntegerField(default=15)
    idle_logout_minutes = models.PositiveSmallIntegerField(default=30)

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(pk=1)[0]


class NamePolicy(models.Model):
    """Names the kiosk refuses on top of coffee/names.py's own list of placeholders - the
    ones only someone who knows the team would think of. Edited on the dashboard's members
    page; one row."""

    blocked_names = models.TextField(blank=True, default="")

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(pk=1)[0]

    def blocked_list(self) -> list[str]:
        return sorted({word.strip().lower() for word in self.blocked_names.replace(",", "\n").splitlines() if word.strip()})


class NightPolicy(models.Model):
    """When the kiosk sleeps - set on the dashboard's System page, carried out by the kiosk
    session itself (install/kiosk/cog-session reads it from the file dashboard/night.py
    writes). One row; off until an admin turns it on. Saturday and Sunday can follow the
    weekdays, stay off all day, or have times of their own."""

    WEEKEND_SAME = "same"
    WEEKEND_ALL_DAY = "all_day"
    WEEKEND_TIMES = "times"
    WEEKEND_CHOICES = [
        (WEEKEND_SAME, gettext_lazy("Like the weekdays")),
        (WEEKEND_ALL_DAY, gettext_lazy("Off all day")),
        (WEEKEND_TIMES, gettext_lazy("Times of its own")),
    ]

    enabled = models.BooleanField(default=False)
    # Also dark while the coffee machine is switched off (dashboard/night.py, MACHINE_OFF_SECONDS), whatever the time.
    follow_machine = models.BooleanField(default=False)
    off_at = models.TimeField(default=datetime.time(20, 0))
    on_at = models.TimeField(default=datetime.time(5, 30))
    weekend = models.CharField(max_length=10, choices=WEEKEND_CHOICES, default=WEEKEND_SAME)
    weekend_off_at = models.TimeField(default=datetime.time(20, 0))
    weekend_on_at = models.TimeField(default=datetime.time(8, 0))

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(pk=1)[0]


class KioskBoards(models.Model):
    """What the kiosk shows everyone standing at the machine: the ranking (who drinks the most)
    and the pillory (who owes money). Both are personal data about colleagues - consumption and
    debts - and can look like behaviour monitoring to a works council, so each is a decision the
    admin takes on the System page. Off on a new device ("privacy by default"); a device that
    already had members when this arrived keeps showing both (migration 0005). The dashboard's own
    pillory page, for whoever collects the money, is not affected."""

    ranking = models.BooleanField(default=False)
    pillory = models.BooleanField(default=False)
    # Who left the water, the grounds or the beans for the next one (MachineIncident) - and who
    # stepped in. Only with a coffee machine; just as personal, so off unless switched on.
    runaways = models.BooleanField(default=False)

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(pk=1)[0]

    def kiosk_views(self) -> list[str]:
        """The ranking screen's tabs, in order - empty: no ranking button at all."""
        return ((["alltime", "month"] if self.ranking else []) + (["pillory"] if self.pillory else [])
                + (["runaways"] if self.runaways and CoffeeMachine.current().configured else []))


class PrivacyContact(models.Model):
    """Who is responsible for the data on this device, as the kiosk's and the portal's privacy notice
    names it (coffee/privacy.py) - Art. 13 GDPR asks for the controller and how to reach them. Free
    text, set on the System page; empty, the notice points to the device's admin."""

    controller = models.CharField(max_length=200, blank=True)

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(pk=1)[0]


class InventoryPolicy(models.Model):
    """Whether the device keeps an inventory, and who books into it. "dashboard": one person keeps
    purchases and stock in the dashboard, paid by a member (credited) or from the coffee box.
    "members": everyone books purchases as a payment in kind at the kiosk and on the phone, and the
    selected ones (Member.may_take_stock) correct the stock there. Off on a new device and on every
    existing one. Switched off, the purchases already booked stay credited."""

    MODE_OFF, MODE_DASHBOARD, MODE_MEMBERS = "off", "dashboard", "members"
    MODES = [
        (MODE_OFF, gettext_lazy("Off")),
        (MODE_DASHBOARD, gettext_lazy("Only in the dashboard: one person keeps purchases and stock")),
        (MODE_MEMBERS, gettext_lazy("For members too: they pay in kind with purchases, at the kiosk and on their phone")),
    ]

    mode = models.CharField(max_length=10, choices=MODES, default=MODE_OFF)
    # Up or down from what a cup cost, for the price suggestion (Inventory → Costs): plus for
    # write-offs, cleaning agents and wear - what no purchase shows -, minus where someone else
    # pays part of the coffee.
    price_adjustment_percent = models.SmallIntegerField(
        default=10, validators=[MinValueValidator(-100), MaxValueValidator(100)])

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(pk=1)[0]

    @property
    def enabled(self):
        """The dashboard's inventory pages."""
        return self.mode != self.MODE_OFF

    @property
    def members_book(self):
        """The kiosk's purchase screen and the portal's tab."""
        return self.mode == self.MODE_MEMBERS


class MemberRetention(models.Model):
    """After how many months a departed member with a settled balance is suggested for deletion -
    on the Members page, the overview and as a task sign on the kiosk (services.departed_members_due).
    Never deleted by itself: the period is measured with the device's clock, which a flat RTC
    battery can put wrong, and a deleted member is gone for good. 0, the default, suggests
    nothing - how long a group keeps its history is the controller's decision (docs/PRIVACY.md)."""

    departed_months = models.PositiveSmallIntegerField(default=0)

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(pk=1)[0]


class DeletionHold(models.Model):
    """A departed member an admin decided to keep although the period is over - with the reason,
    so the next admin knows why (an open dispute, a returning colleague ...). Such a member is no
    longer suggested for deletion (services.departed_members_due); reactivating them drops it."""

    member = models.OneToOneField("coffee.Member", on_delete=models.CASCADE, related_name="deletion_hold")
    reason = models.CharField(max_length=200)
    held_by = models.CharField(max_length=150, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class CoffeeMachine(models.Model):
    """The coffee machine this device talks to, if any (dashboard → Coffee machine). Optional: with
    "none", the default, the bridge container idles and the kiosk books from the tally alone, as it
    always did. Sent to the bridge as its retained config (coffee.machine.config_payload)."""

    DRIVER_NONE, DRIVER_JURA_BLE = "none", "jura_ble"
    DRIVERS = [
        (DRIVER_NONE, gettext_lazy("None - the tally only")),
        (DRIVER_JURA_BLE, gettext_lazy("JURA over Bluetooth (Smart Connect or built-in)")),
    ]
    # Where the host's Bluetooth comes from: a USB stick needs nothing but the Bluetooth service, the
    # Pi's own radio is switched off by the installer (dtoverlay=disable-bt) and needs a restart.
    ADAPTER_USB, ADAPTER_ONBOARD = "usb", "onboard"
    ADAPTERS = [
        (ADAPTER_USB, gettext_lazy("USB Bluetooth stick")),
        (ADAPTER_ONBOARD, gettext_lazy("The Raspberry Pi's own Bluetooth (needs a restart)")),
    ]

    driver = models.CharField(max_length=20, choices=DRIVERS, default=DRIVER_NONE)
    adapter = models.CharField(max_length=10, choices=ADAPTERS, default=ADAPTER_USB)
    address = models.CharField(max_length=40, blank=True)
    name = models.CharField(max_length=100, blank=True)  # the model, as found when it was connected
    # The machine's own keys locked while CoffeePy is connected, so nothing is brewed past the tally.
    # The lock drops by itself shortly after the connection is lost - never a machine nobody can use.
    block_manual = models.BooleanField(default=True)
    # An admin's own photo of the machine, shown instead of the drawing of its product line
    # (coffee/machine_image.py). In the database, so a backup carries it along; made small in the browser
    # before the upload - the image has no Pillow to do it here. Deferred: the kiosk polls past this row.
    photo = models.BinaryField(null=True, blank=True, editable=False)
    photo_type = models.CharField(max_length=20, blank=True)
    photo_digest = models.CharField(max_length=16, blank=True)
    # Machine care (coffee/care.py): whether members may start it at the kiosk - the keys are free meanwhile, so
    # it is the admin's choice -, and the one that runs.
    care_by_members = models.BooleanField(default=False)
    care_since = models.DateTimeField(null=True, blank=True, editable=False)
    care_until = models.DateTimeField(null=True, blank=True, editable=False)
    care_by = models.CharField(max_length=150, blank=True, editable=False)

    @classmethod
    def current(cls):
        return cls.objects.defer("photo").get_or_create(pk=1)[0]

    @property
    def enabled(self) -> bool:
        return self.driver != self.DRIVER_NONE

    @property
    def configured(self) -> bool:
        return self.enabled and bool(self.address)

    def in_care(self, now=None) -> bool:
        return self.configured and self.care_since is not None and (now or timezone.now()) < self.care_until
