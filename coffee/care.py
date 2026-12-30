"""Machine care: someone cleans or descales the coffee machine, or changes its filter. Meanwhile its keys are
free (config_payload, what the bridge goes by), nothing is ordered from it (machine.brewing_available,
takes_orders) and the line stands still with everyone's place kept (coffee/turns.py).

Admins start it in the dashboard, members at the kiosk if an admin allows it (CoffeeMachine.care_by_members).
It ends with "Done" - or by itself after CARE_SECONDS, so a forgotten one doesn't leave the machine open for
good; not while the machine runs a programme, as far as it says so."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from coffee import machine, turns
from coffee.models import MachineTurn

CARE_SECONDS = 3600
# A programme still running (or one that paused for someone to press a key) keeps it open this much longer, over
# and over - until CARE_MAX_SECONDS after the start: whatever the machine says, it is over some day.
EXTEND_SECONDS = 600
CARE_MAX_SECONDS = 3 * 3600


def _row():
    from dashboard.models import CoffeeMachine  # noqa: PLC0415 - dashboard imports coffee

    return CoffeeMachine.objects.defer("photo").select_for_update().filter(pk=1).first()


def start(by: str, now=None) -> bool:
    """False while the machine makes something (or there is none, or its care runs already)."""
    now = now or timezone.now()
    with transaction.atomic():
        row = _row()
        if (row is None or not row.configured or row.in_care(now) or turns.machine_busy(now)
                or MachineTurn.objects.filter(state=MachineTurn.BREWING).exists()):
            return False
        row.care_since, row.care_until, row.care_by = now, now + timedelta(seconds=CARE_SECONDS), by[:150]
        row.save(update_fields=["care_since", "care_until", "care_by"])
        # Whoever was called waits again, in their old place: their minute can't run out meanwhile.
        MachineTurn.objects.filter(state=MachineTurn.CALLED).update(state=MachineTurn.WAITING, called_at=None)
    machine.send_config()
    return True


def finish(now=None) -> bool:
    """Orders again, keys locked again. False if no care was running."""
    now = now or timezone.now()
    with transaction.atomic():
        row = _row()
        if row is None or row.care_since is None:
            return False
        # care_until stays, as the time it ended: from then on the line waits for the machine (turns.advance).
        row.care_since, row.care_until, row.care_by = None, min(now, row.care_until or now), ""
        row.save(update_fields=["care_since", "care_until", "care_by"])
    machine.send_config()
    return True


def housekeeping(now=None):
    """Extends a care whose programme still runs, ends one that was forgotten (the listener, every half minute)."""
    from dashboard import audit  # noqa: PLC0415 - dashboard imports coffee
    from dashboard.models import CoffeeMachine  # noqa: PLC0415

    now = now or timezone.now()
    row = CoffeeMachine.current()
    if row.care_since is None:
        return
    status = machine.status()
    phase = (status["state"].get("progress") or {}).get("phase", "idle")
    if status["connected"] and phase not in machine.PHASES_AT_REST:
        until = min(now + timedelta(seconds=EXTEND_SECONDS), row.care_since + timedelta(seconds=CARE_MAX_SECONDS))
        if until > row.care_until:
            CoffeeMachine.objects.filter(pk=1, care_since=row.care_since).update(care_until=until)
            return
    if now >= row.care_until and finish(now):
        audit.log_actor("coffee machine", "machine.care_end", details="by itself")
