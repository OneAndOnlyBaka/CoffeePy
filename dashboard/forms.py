import re

from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm
from django.core.validators import MaxValueValidator, MinValueValidator
from django.utils import timezone
from django.utils.translation import gettext_lazy, pgettext_lazy

from .models import (
    POLICY_LIMITS,
    CoffeeMachine,
    InventoryPolicy,
    KioskBoards,
    MemberRetention,
    NamePolicy,
    PrivacyContact,
    NightPolicy,
    PasswordPolicy,
)
from coffee import names
from coffee.models import (
    CASH_METHOD_NAME,
    PURCHASE_METHOD_NAME,
    BackupSettings,
    CoffeeSort,
    InventoryItem,
    Member,
    Order,
    Payment,
    PaymentMethod,
    Purchase,
    payment_method_label,
)


class CoffeeSortForm(forms.ModelForm):
    class Meta:
        model = CoffeeSort
        fields = ["name", "price", "machine_strokes", "without_machine"]
        # Spelled out (as Django would derive them from the field names) so they can be
        # translated without touching the models.
        labels = {
            "name": gettext_lazy("Name"),
            "price": gettext_lazy("Price"),
            "machine_strokes": gettext_lazy("Machine strokes"),
            "without_machine": gettext_lazy("Offered without the coffee machine (tea, a biscuit) - never obsolete"),
        }


def _iban_ok(iban):
    """ISO 13616: country, check digits, then the account; mod 97 of the rearranged number is 1."""
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", iban):
        return False
    digits = "".join(str(int(c, 36)) for c in iban[4:] + iban[:4])
    return int(digits) % 97 == 1


class PaymentMethodForm(forms.ModelForm):
    """One form for every provider; paymentmethod_form.html shows only the fields of the one picked
    (PaymentMethod.PROVIDER_FIELDS), and clean() asks for those and clears the rest."""

    class Meta:
        model = PaymentMethod
        fields = ["name", "provider", "identifier", "link_template", "recipient", "iban", "bic", "purpose",
                  "is_active", "order"]
        labels = {
            "name": gettext_lazy("Name"),
            "provider": gettext_lazy("Provider"),
            "identifier": gettext_lazy("Identifier"),
            "link_template": gettext_lazy("Link template"),
            "recipient": gettext_lazy("Recipient"),
            "iban": "IBAN",
            "bic": gettext_lazy("BIC (optional)"),
            "purpose": gettext_lazy("Purpose"),
            "is_active": gettext_lazy("Is active"),
            # Context: the kiosk's "Order" (to order a coffee) is a different word in German.
            "order": pgettext_lazy("position in a list", "Order"),
        }
        help_texts = {
            # The identifier means something else for each PayPal variant - the template shows
            # the help text that fits (IDENTIFIER_HELP).
            "identifier": "",
            "link_template": gettext_lazy(
                'Optional "{amount}" placeholder for what is owed '
                '(e.g. https://example.com/pay/{amount}EUR); leave the placeholder out for '
                "a static link, or the whole field blank for no link at all."
            ),
            "recipient": gettext_lazy("The account holder's name, as the bank knows it."),
            "purpose": gettext_lazy(
                'What the transfer says, e.g. "Coffee {member}" - {member} becomes the name of whoever '
                "pays, so you can tell the transfers apart."
            ),
            "order": gettext_lazy(
                "Display order among payment methods (lowest number first), e.g. in the "
                '"Paid via" dropdown and the row of pay buttons/QR codes on the kiosk and '
                "phone. Methods with the same number are sorted alphabetically by name "
                "instead. Leave at 0 if you don't care about the order."
            ),
        }

    IDENTIFIER_HELP = {
        PaymentMethod.PROVIDER_PAYPAL_ME: gettext_lazy('Your paypal.me username, e.g. "coffeefund".'),
        PaymentMethod.PROVIDER_PAYPAL_POOL: gettext_lazy("The pool's URL, or just the ID at the end of it."),
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Which providers each field belongs to, for the template's data-providers.
        for name in self.fields:
            providers = [p for p, names in PaymentMethod.PROVIDER_FIELDS.items() if name in names]
            self.fields[name].providers = " ".join(providers)
        self.fields["identifier"].provider_help = list(self.IDENTIFIER_HELP.items())

    def clean_name(self):
        # Both are stored as method names and mean something of their own - a method called
        # "Purchase" would look like a credit from the inventory.
        name = self.cleaned_data["name"].strip()
        if name.casefold() in (CASH_METHOD_NAME.casefold(), PURCHASE_METHOD_NAME.casefold()):
            raise forms.ValidationError(gettext_lazy("This name is reserved - choose another one."))
        return name

    def clean_iban(self):
        return re.sub(r"\s+", "", self.cleaned_data["iban"]).upper()

    def clean_bic(self):
        return re.sub(r"\s+", "", self.cleaned_data["bic"]).upper()

    def clean(self):
        cleaned = super().clean()
        provider = cleaned.get("provider")
        wanted = PaymentMethod.PROVIDER_FIELDS.get(provider, ())
        for field in ("identifier", "link_template", "recipient", "iban", "bic", "purpose"):
            if field not in wanted:
                cleaned[field] = ""  # a leftover of another provider, invisible in the form
        required = gettext_lazy("This provider needs it.")
        if provider in (PaymentMethod.PROVIDER_PAYPAL_ME, PaymentMethod.PROVIDER_PAYPAL_POOL):
            if not cleaned.get("identifier", "").strip():
                self.add_error("identifier", required)
        if provider == PaymentMethod.PROVIDER_GIROCODE:
            if not cleaned.get("recipient", "").strip():
                self.add_error("recipient", required)
            iban = cleaned.get("iban", "")
            if not iban:
                self.add_error("iban", required)
            elif not _iban_ok(iban):
                self.add_error("iban", gettext_lazy("This is not a valid IBAN - check it for a typo."))
            bic = cleaned.get("bic", "")
            if bic and not re.fullmatch(r"[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?", bic):
                self.add_error("bic", gettext_lazy("A BIC has 8 or 11 letters and digits."))
            # A member's name fills {member} - the kiosk takes up to 20 characters; without room for
            # it the purpose gets cut, and the transfer no longer says who paid.
            purpose = cleaned.get("purpose", "")
            room = 140 - len(purpose.replace(PaymentMethod.MEMBER_PLACEHOLDER, ""))
            if PaymentMethod.MEMBER_PLACEHOLDER in purpose and room < 20:
                self.add_error("purpose", gettext_lazy("Too long to leave room for the member's name."))
        return cleaned


class MemberForm(forms.ModelForm):
    class Meta:
        model = Member
        fields = ["uid", "nickname", "favourite_coffee", "may_take_stock"]
        labels = {
            "uid": gettext_lazy("Uid"),
            "nickname": gettext_lazy("Name"),
            "favourite_coffee": gettext_lazy("Favourite coffee"),
            "may_take_stock": gettext_lazy("May take stock"),
        }
        help_texts = {"nickname": names.MESSAGES["format"],
                      "may_take_stock": gettext_lazy("Corrects the stock at the kiosk and on the phone.")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not InventoryPolicy.current().members_book:  # the stock-take at the kiosk and on the phone
            del self.fields["may_take_stock"]
        if self.instance.pk:
            # uid is the primary key - editing it would mean creating a different row
            # (order/payment history is tied to the old one), so only allow setting it
            # once, at creation.
            self.fields["uid"].disabled = True
        self.fields["nickname"].required = True

    def clean_nickname(self):
        # The same rules as at the kiosk (coffee/names.py) - an admin entering "Tom" would
        # otherwise only push the question to Tom's next coffee.
        name = names.normalize(self.cleaned_data.get("nickname", ""))
        problem = names.problem(name, member=self.instance if self.instance.pk else None)
        if problem:
            raise forms.ValidationError(names.message(problem))
        return name


ROLE_ADMIN, ROLE_MANAGER = "admin", "manager"
ROLE_CHOICES = [
    # An admin is a Django superuser: everything, including the System pages and this one.
    (ROLE_ADMIN, gettext_lazy("Admin - everything, including system and users")),
    (ROLE_MANAGER, gettext_lazy("Manager - members, bookings, coffee sorts, payment methods")),
]


class DashboardUserForm(forms.ModelForm):
    """Name, role and whether the account may log in. The password is set separately
    (UserCreateForm adds it for a new account, SetPasswordForm changes it)."""

    role = forms.ChoiceField(label=gettext_lazy("Role"), choices=ROLE_CHOICES, widget=forms.RadioSelect)

    class Meta:
        model = get_user_model()
        fields = ["username", "is_active"]
        labels = {
            "username": gettext_lazy("Username"),
            "is_active": gettext_lazy("May log in"),
        }
        help_texts = {
            "username": "",
            "is_active": gettext_lazy("Untick to lock the account without deleting it."),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["role"].initial = ROLE_ADMIN if self.instance.pk and self.instance.is_superuser else ROLE_MANAGER

    def save(self, commit=True):
        user = super().save(commit=False)
        user.is_superuser = user.is_staff = self.cleaned_data["role"] == ROLE_ADMIN
        if commit:
            user.save()
        return user


class UserCreateForm(DashboardUserForm):
    password1 = forms.CharField(label=gettext_lazy("Password"), strip=False, widget=forms.PasswordInput,
                                help_text=password_validation.password_validators_help_text_html)
    password2 = forms.CharField(label=gettext_lazy("Password again"), strip=False, widget=forms.PasswordInput)
    must_change_password = forms.BooleanField(
        label=gettext_lazy("Must set a new password at the first login"), required=False, initial=True,
        help_text=gettext_lazy("Recommended: then only the new user knows their password."))

    class Meta(DashboardUserForm.Meta):
        fields = ["username"]

    def clean_password2(self):
        first, second = self.cleaned_data.get("password1"), self.cleaned_data.get("password2")
        if first and second and first != second:
            raise forms.ValidationError(gettext_lazy("The two passwords don't match."))
        password_validation.validate_password(second, self.instance)
        return second

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password2"])
        if commit:
            user.save()
        return user


def _payment_method_choices():
    """Cash, every configured method, and - when editing - whatever the payment was
    recorded with, even if that method has since been renamed or removed."""
    names = [CASH_METHOD_NAME] + list(PaymentMethod.objects.values_list("name", flat=True))
    return [(name, payment_method_label(name)) for name in dict.fromkeys(names)]


class CommaDecimalField(forms.DecimalField):
    """An amount typed either way, "1,50" or "1.50" - German fingers type the comma, and a
    number input would refuse it (the kiosk's pay view does the same)."""

    widget = forms.TextInput(attrs={"inputmode": "decimal"})

    def to_python(self, value):
        if isinstance(value, str):
            value = value.strip().replace(",", ".")
        return super().to_python(value)


class LocalDateTimeInput(forms.DateTimeInput):
    input_type = "datetime-local"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%dT%H:%M", **kwargs)


class PaymentForm(forms.ModelForm):
    """A payment entered or corrected by hand - e.g. cash handed over in person."""

    method_name = forms.ChoiceField(label=gettext_lazy("Paid via"))

    class Meta:
        model = Payment
        fields = ["member", "value", "method_name", "created_at", "info"]
        labels = {
            "member": gettext_lazy("Member"),
            "value": gettext_lazy("Amount (€)"),
            "created_at": gettext_lazy("Date and time"),
            "info": gettext_lazy("Note"),
        }
        widgets = {"created_at": LocalDateTimeInput()}
        field_classes = {"value": CommaDecimalField}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        choices = _payment_method_choices()
        current = self.instance.method_name if self.instance.pk else None
        if current and current not in dict(choices):
            choices.append((current, payment_method_label(current)))
        self.fields["method_name"].choices = choices
        self.fields["member"].queryset = Member.objects.order_by("nickname", "uid")
        self.fields["created_at"].input_formats = ["%Y-%m-%dT%H:%M"]
        if not self.instance.pk:
            self.fields["created_at"].initial = timezone.localtime().replace(second=0, microsecond=0)

    def clean_value(self):
        value = self.cleaned_data["value"]
        if value == 0:
            raise forms.ValidationError(gettext_lazy("Enter an amount other than 0."))
        return value


class OrderForm(forms.ModelForm):
    """Correcting a booked coffee - the wrong sort, a price, the number of cups."""

    class Meta:
        model = Order
        fields = ["coffee_sort", "value", "machine_strokes", "created_at"]
        labels = {
            "coffee_sort": gettext_lazy("Coffee sort"),
            "value": gettext_lazy("Price (€)"),
            "machine_strokes": gettext_lazy("Cups"),
            "created_at": gettext_lazy("Date and time"),
        }
        widgets = {"created_at": LocalDateTimeInput()}
        field_classes = {"value": CommaDecimalField}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["created_at"].input_formats = ["%Y-%m-%dT%H:%M"]


class AdminSetPasswordForm(SetPasswordForm):
    """An admin setting someone else's password - by default they have to replace it at
    their next login, so it stays theirs alone."""

    must_change_password = forms.BooleanField(
        label=gettext_lazy("Must set a new password at the next login"), required=False, initial=True)


class OwnPasswordChangeForm(PasswordChangeForm):
    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("new_password2")
        if password and self.user.check_password(password):
            self.add_error("new_password2", gettext_lazy("The new password must differ from the current one."))
        return cleaned


class PasswordPolicyForm(forms.ModelForm):
    """The login rules, each kept within POLICY_LIMITS."""

    class Meta:
        model = PasswordPolicy
        fields = list(POLICY_LIMITS)
        labels = {
            "min_length": gettext_lazy("Minimum length"),
            "min_kinds": gettext_lazy("Character kinds needed"),
            "passphrase_length": gettext_lazy("Passphrase: minimum length"),
            "passphrase_kinds": gettext_lazy("Passphrase: character kinds needed"),
            "lock_after_failures": gettext_lazy("Lock after this many failed logins"),
            "lock_minutes": gettext_lazy("Lock for (minutes)"),
            "idle_logout_minutes": gettext_lazy("Log out after inactivity (minutes)"),
        }
        help_texts = {
            "min_kinds": gettext_lazy("Of the four: lower case, upper case, digits, other characters."),
            "passphrase_length": gettext_lazy("A long password may make do with fewer kinds. 0 turns this off."),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, (low, high) in POLICY_LIMITS.items():
            field = self.fields[name]
            field.min_value, field.max_value = low, high
            field.validators += [MinValueValidator(low), MaxValueValidator(high)]
            field.widget.attrs.update(min=low, max=high)
            extra = gettext_lazy("Allowed: %(low)s to %(high)s.") % {"low": low, "high": high}
            field.help_text = f"{field.help_text} {extra}".strip()

    def clean(self):
        cleaned = super().clean()
        passphrase, minimum = cleaned.get("passphrase_length"), cleaned.get("min_length")
        if passphrase and minimum and passphrase <= minimum:
            self.add_error("passphrase_length", gettext_lazy("Longer than the minimum length - or 0."))
        return cleaned


BACKUP_LIMITS = {
    "interval_minutes": (15, 1440),
    "keep_recent": (1, 500),
    "keep_daily": (0, 90),
    "keep_weekly": (0, 52),
    "keep_monthly": (0, 60),
}


class BackupSettingsForm(forms.ModelForm):
    class Meta:
        model = BackupSettings
        fields = list(BACKUP_LIMITS)
        labels = {
            "interval_minutes": gettext_lazy("Back up every (minutes)"),
            "keep_recent": gettext_lazy("Keep the newest"),
            "keep_daily": gettext_lazy("Then one a day, for (days)"),
            "keep_weekly": gettext_lazy("Then one a week, for (weeks)"),
            "keep_monthly": gettext_lazy("Then one a month, for (months)"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, (low, high) in BACKUP_LIMITS.items():
            field = self.fields[name]
            field.validators += [MinValueValidator(low), MaxValueValidator(high)]
            field.widget.attrs.update(min=low, max=high)
            field.help_text = gettext_lazy("Allowed: %(low)s to %(high)s.") % {"low": low, "high": high}


RESTORE_PART_CHOICES = [
    ("database", gettext_lazy("Data: members, bookings, coffee sorts, dashboard logins")),
    ("certificates", gettext_lazy("Certificates and the device CA - phones keep trusting the device")),
    ("identity", gettext_lazy("Device identity - its backup stick becomes this device's")),
    ("settings", gettext_lazy("Settings: language, address, time zone, log retention")),
]


class RestoreForm(forms.Form):
    """What to bring back from a backup, and the confirmation. The parts beyond the data are
    for a replacement device; on the same device the data alone is the usual choice."""

    parts = forms.MultipleChoiceField(label=gettext_lazy("Restore"), choices=RESTORE_PART_CHOICES,
                                      widget=forms.CheckboxSelectMultiple, initial=["database"])
    passphrase = forms.CharField(
        label=gettext_lazy("Passphrase"), required=False, strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "off"}),
        help_text=gettext_lazy("Only for an encrypted backup made with a different passphrase than this device's."))
    confirm = forms.CharField(label=gettext_lazy("Type DELETE to confirm"), widget=forms.TextInput(
        attrs={"autocomplete": "off"}))

    def __init__(self, *args, device_backup=True, **kwargs):
        super().__init__(*args, **kwargs)
        if not device_backup:  # an older database dump has nothing else in it
            self.fields["parts"].choices = RESTORE_PART_CHOICES[:1]

    def clean_confirm(self):
        if self.cleaned_data["confirm"].strip() != "DELETE":
            raise forms.ValidationError(gettext_lazy("Type DELETE to confirm - nothing was changed."))
        return "DELETE"


class NamePolicyForm(forms.ModelForm):
    class Meta:
        model = NamePolicy
        fields = ["blocked_names"]
        labels = {"blocked_names": gettext_lazy("Blocked first names")}
        help_texts = {"blocked_names": gettext_lazy(
            "One per line - on top of the usual placeholders (test, name, user, ...), which are always refused.")}
        widgets = {"blocked_names": forms.Textarea(attrs={"rows": 4})}


class MemberRetentionForm(forms.ModelForm):
    departed_months = forms.IntegerField(
        label=gettext_lazy("Suggest departed members for deletion after (months)"), min_value=0, max_value=120,
        help_text=gettext_lazy("0: never. Only members whose balance is settled. Nothing is deleted by itself - "
                               "you decide for each one."))

    class Meta:
        model = MemberRetention
        fields = ["departed_months"]


class NightPolicyForm(forms.ModelForm):
    class Meta:
        model = NightPolicy
        fields = ["enabled", "off_at", "on_at", "weekend", "weekend_off_at", "weekend_on_at", "follow_machine"]
        labels = {"enabled": gettext_lazy("Switch the kiosk off at night"), "off_at": gettext_lazy("Off from"),
                  "follow_machine": gettext_lazy("Also switch it off while the coffee machine is off"),
                  "on_at": gettext_lazy("On again from"), "weekend": gettext_lazy("Saturday and Sunday"),
                  "weekend_off_at": gettext_lazy("Weekend: off from"),
                  "weekend_on_at": gettext_lazy("Weekend: on again from")}
        help_texts = {"follow_machine": gettext_lazy(
            "Dark once the machine has been gone for five minutes - switched off by hand or by its own timer - and on "
            "again within about two minutes of switching it on. Taps in between are not booked, as at night.")}
        widgets = {name: forms.TimeInput(attrs={"type": "time"}, format="%H:%M")
                   for name in ("off_at", "on_at", "weekend_off_at", "weekend_on_at")}

    def clean(self):
        cleaned = super().clean()
        same = gettext_lazy("Off and on at the same time would be no night at all.")
        if cleaned.get("enabled") and cleaned.get("off_at") == cleaned.get("on_at"):
            self.add_error("on_at", same)
        if (cleaned.get("enabled") and cleaned.get("weekend") == NightPolicy.WEEKEND_TIMES
                and cleaned.get("weekend_off_at") == cleaned.get("weekend_on_at")):
            self.add_error("weekend_on_at", same)
        return cleaned


class KioskBoardsForm(forms.ModelForm):
    class Meta:
        model = KioskBoards
        fields = ["ranking", "pillory", "runaways"]
        labels = {"ranking": gettext_lazy("Ranking at the kiosk (most cups, all time and this month)"),
                  "pillory": gettext_lazy("Pillory at the kiosk (who owes money)"),
                  "runaways": gettext_lazy("\"Ran off\" at the kiosk (who left water, grounds or beans for the next "
                                           "one, and who stepped in) - only with a coffee machine")}


class PrivacyContactForm(forms.ModelForm):
    class Meta:
        model = PrivacyContact
        fields = ["controller"]
        labels = {"controller": gettext_lazy("Responsible for the data (name and how to reach them)")}
        help_texts = {"controller": gettext_lazy("Shown in the privacy notice at the kiosk and on the phone. "
                                                 "Empty: \"the admin of this device\".")}


class InventoryPolicyForm(forms.ModelForm):
    class Meta:
        model = InventoryPolicy
        fields = ["mode"]
        widgets = {"mode": forms.RadioSelect}
        labels = {"mode": gettext_lazy("Inventory")}


class PriceAdjustmentForm(forms.ModelForm):
    class Meta:
        model = InventoryPolicy
        fields = ["price_adjustment_percent"]
        labels = {"price_adjustment_percent": gettext_lazy("Price adjustment in %")}
        help_texts = {"price_adjustment_percent": gettext_lazy(
            "Up or down from what a cup cost: plus for write-offs, cleaning agents and wear - what no purchase "
            "shows -, minus if someone else pays part of the coffee.")}


class InventoryItemForm(forms.ModelForm):
    class Meta:
        model = InventoryItem
        fields = ["name", "unit", "is_active", "order"]
        labels = {
            "name": gettext_lazy("Name"),
            "unit": gettext_lazy("Unit"),
            "is_active": gettext_lazy("Can be booked"),
            "order": pgettext_lazy("position in a list", "Order"),
        }
        help_texts = {"unit": gettext_lazy('What the quantity counts, e.g. "kg", "l" or "pack".')}


class PurchaseForm(forms.ModelForm):
    """A purchase entered or corrected by hand - its credit follows (services.update_purchase); no
    member means it was paid from the coffee box."""

    class Meta:
        model = Purchase
        fields = ["member", "item", "quantity", "price", "created_at", "info"]
        labels = {
            "member": gettext_lazy("Paid by"),
            "item": gettext_lazy("Item"),
            "quantity": gettext_lazy("Quantity"),
            "price": gettext_lazy("Total price paid (€)"),
            "created_at": gettext_lazy("Date and time"),
            "info": gettext_lazy("Note"),
        }
        widgets = {"created_at": LocalDateTimeInput()}
        field_classes = {"quantity": CommaDecimalField, "price": CommaDecimalField}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["member"].queryset = Member.objects.order_by("nickname", "uid")
        self.fields["member"].empty_label = gettext_lazy("The coffee box (nobody is credited)")
        self.fields["member"].help_text = gettext_lazy("A member gets the price credited to their balance.")
        items = InventoryItem.objects.filter(is_active=True)
        if self.instance.pk:
            items = items | InventoryItem.objects.filter(pk=self.instance.item_id)
        self.fields["item"].queryset = items.distinct()
        self.fields["created_at"].input_formats = ["%Y-%m-%dT%H:%M"]
        if not self.instance.pk:
            self.fields["created_at"].initial = timezone.localtime().replace(second=0, microsecond=0)

    def clean_quantity(self):
        quantity = self.cleaned_data["quantity"]
        if quantity <= 0:
            raise forms.ValidationError(gettext_lazy("Enter a quantity above 0."))
        return quantity

    def clean_price(self):
        price = self.cleaned_data["price"]
        if price <= 0:
            raise forms.ValidationError(gettext_lazy("Enter a price above 0."))
        return price


class CoffeeMachineForm(forms.ModelForm):
    class Meta:
        model = CoffeeMachine
        fields = ["driver", "adapter", "block_manual", "care_by_members"]
        widgets = {"driver": forms.RadioSelect, "adapter": forms.RadioSelect}
        labels = {"driver": gettext_lazy("Coffee machine"), "adapter": gettext_lazy("Bluetooth"),
                  "block_manual": gettext_lazy("Lock the machine's own keys"),
                  "care_by_members": gettext_lazy("Members may start the machine care")}
        help_texts = {"block_manual": gettext_lazy(
            "Nothing can be brewed past the tally while CoffeePy is connected. If the connection is lost, "
            "the machine unlocks itself within a minute."),
                      "care_by_members": gettext_lazy(
            "At the kiosk, with their card: for cleaning and descaling the machine's keys are unlocked and nothing "
            "is ordered from it. Coffee made at the machine meanwhile is not booked. Admins can always start it here.")}
