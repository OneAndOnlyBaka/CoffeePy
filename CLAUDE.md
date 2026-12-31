# Working on CoffeePy

Notes for whoever (or whatever) edits this repo next. [README.md](README.md) covers what the
project *is*, [docs/](docs/INDEX.md) how it is built and deployed; this file covers what bites
you while changing it.

## Running things

No Django is installed system-wide on the dev box - use the git-ignored `.venv`, or make one
first if the checkout has none (see the Development section of docs/QUICKSTART.md). Then:

```bash
export DJANGO_TEST_SQLITE=1 DJANGO_SECRET_KEY=dev   # both are required, also for tests
python manage.py test                                # everything; ends with "Ran N tests in Ts"
python manage.py test kiosk.tests.test_thank_you     # single module
python manage.py runserver
```

`DJANGO_TEST_SQLITE=1` swaps Postgres for a local SQLite file; without it every command tries
to reach the `db` container. CI (`.github/workflows/ci.yml`) runs that suite (plus `makemigrations --check`), the same
suite against PostgreSQL with the coverage below, the audit (see "Every PR is audited"), and
a lint job of correctness checks only: ruff `F`/`E9`, ShellCheck errors, zizmor on the workflows,
gitleaks over the history. No formatter, no type checker.
The suite only grows, so don't trust a count or a duration written down anywhere: the last
lines of a run say how many tests ran and how long they took, and `skipped=N` how many need
something SQLite can't give them.

`scripts/test.sh [labels]` runs the same suite in containers (`docker-compose.test.yml`) against
a real PostgreSQL and with the image's `pg_dump`/`openssl`, which is where those skipped
backup/restore tests run - and it ends with a branch-coverage report (`.coveragerc`). The
backup and update code (`coffee/backups.py`, `dashboard/restore_jobs.py`, `dashboard/views_backup.py`,
`dashboard/views_update.py`, `install/storage_helper.py`, `install/update_watcher.py`) is kept
at full line and branch coverage; read the report's Miss/BrPart columns for those files.

## The four apps

| App | Who looks at it | Auth |
|---|---|---|
| `coffee/` | nobody - models, `services.py` (all ORM queries), management commands | - |
| `kiosk/` | the touchscreen next to the machine | NFC card tap, session only |
| `dashboard/` | admins, on a phone or PC | Django auth, `@superuser_required` for the destructive parts |
| `portal/` | members, on their own phone | `@portal_login_required` (rolling 6-month session from a one-time link QR) |

Rules that hold across all four:

- **Queries live in `coffee/services.py`**, not in views. It's ported from the legacy app's
  `DatabaseConnector` and is where anything aggregate belongs.
- **"Cups" means `Order.machine_strokes`**, not `Order` rows - a jug is two cups. Every
  ranking, statistic and comparison counts strokes (the one exception, the statistics page's sort
  distribution, counts orders on purpose - docs/CALCULATIONS.md). Getting this wrong is invisible in tests
  with one-stroke fixtures.
- **Everything that changes data gets an audit row** via `dashboard.audit.log(request,
  "noun.verb", …)`, right after the change succeeds - in the dashboard, the kiosk and the
  portal alike (the latter two pass the member as `actor`). Source and client address are
  filled in from the request; failures get `outcome="failure"`. Background work uses
  `audit.log_actor(...)`, the host's processes append to `data/storage/events.jsonl`. The log
  is the BSI-style record of what happened on the device - a new action that doesn't write
  one is a gap. Login locking counts failed logins *in this table* (`dashboard/security.py`),
  so a reset or a restore also clears running locks. The login rules themselves live in the
  database (`dashboard.models.PasswordPolicy`, "Login & passwords"), within `POLICY_LIMITS`;
  a password that a stricter rule outdates is caught at its owner's next login.
  The kiosk's ranking cache relies on it: `services.ranking_fingerprint()` includes the
  newest audit id, which is the only thing that moves when an old booking is corrected.
- **There is no Django admin.** Dashboard users and their roles (admin = superuser, manager)
  live in the dashboard's "Dashboard users"; corrections to orders/payments in "Bookings".
  A new page goes into `dashboard/templatetags/dashboard_nav.py` - sidebar, phone tabs and
  the "More" sheet are all drawn from that one list.
- **A member's name is "First L."** or a short code like "AB" (`coffee/names.py`: format,
  placeholders, keyboard mashing, no two active members alike, plus the admin's list in
  `dashboard.models.NamePolicy`). What the legacy database showed shaped it: a name that only
  lacks the form ("Anna B") is fixed silently at the next tap, and a bare first name is offered
  back as the start of the new one (`names.fixable`, `names.suggestion`). The
  kiosk won't take an order from a member whose name fails it - the card tap goes to the
  name screen first (`then_mode` in the session; the kiosk's purchase screen does the same) - and the dashboard's member form applies
  the same rules. So **test fixtures that order need a valid name** (`"Alice X."`), and so do
  the manual's demo members (`demo_data.py` NAMES).
- **Nothing is booked for a member who hasn't confirmed the privacy notice** (`coffee/privacy.py`):
  the card tap shows it first - a new card before its name - and every booking view refuses past it
  (`kiosk.views._in_session`, the portal's `portal_privacy_required`). So test fixtures that book
  also need `privacy_version=privacy.VERSION`, as do `demo_data.py` and the Pi's UI tests' probe
  member. Raising `VERSION` asks everyone again. The notice links docs/PRIVACY.md on GitHub (master):
  what it says about the data has to stay true there.
- Tests live in `<app>/tests/test_*.py`. UI text is bilingual - see "Two languages" below.
- **Green finishes, red leaves.** The green button on the right does the thing, closes the screen and says
  so where it lands: Settings' Save logs out with "Saved" for `SETTINGS_SAVED_SECONDS`, "My coffees" goes back
  to Settings with a notice (and Settings' form is saved on the way in), Pay names the amount, the portal goes
  back home. Red "✕ Cancel" on the left leaves without changing anything. Purchase and stock-take stay open
  after booking on purpose - several items in a row. Staying on a screen behind a "Saved" left people unsure
  whether they were done (2026-11-28).
- **A change users can see also changes the manual** (`docs/MANUAL.de.md` + `.en.md`, with
  screenshots in both languages; what members do at the kiosk or on the phone also the one-page
  `docs/MEMBERS.de.md` + `.en.md`, which carries no numbers on purpose - `coffee/tests/test_docs.py`
  checks that, the two manuals' sections and screenshots, every link in docs/, and the numbers the
  manuals take from the code). Before a branch is done, the `doc-drift` skill's report
  (`drift_report.py --since master`) lists every doc line that names what the branch changed - the `user-manual` skill in `.claude/skills/` has the
  mapping and the capture scripts. Not done until both manuals match - unless the user says
  to review it first: then no screenshots and no manual edits until they approve (see the skill).

## The kiosk polls, and that breaks things

`#panel` is re-fetched every ~500ms (`static/kiosk/panel_scroll.js`) so a card tap shows up
immediately. Consequences, all of which have already caused bugs:

- **A swapped-in `<img>` restarts its animated gif at frame 0.** So does `hx-preserve`, which
  moves the live node and thereby detaches/re-attaches it. `panel_stable_swap.js` skips the
  swap entirely when a poll returns byte-identical HTML - that, and only that, is what lets
  the "thank you" gifs play through. Do not put anything varying per render (a countdown, a
  csrf token) into a screen whose animation has to survive - which is why the "apply your
  card" screens' clock is filled in by `static/kiosk/clock.js` instead of `{% now %}`.
  `test_wait_screen_is_identical_from_poll_to_poll` guards that. Their GIFs come from
  `scripts/make_wait_gifs.py`.
- **Every screen stays byte-identical from poll to poll** until something happens - not only for
  the GIFs: each swap of a differing panel tears its layout down, and that is where Chromium's
  renderer crashed (below; cog, the kiosk's browser now, didn't - but the rule stays: devices
  without cog still run Chromium, and a swap is layout work on a Pi 3 either way). So no `{% csrf_token %}` inside `#panel` (Django re-masks it on every
  render; the token goes along as `hx-headers` on `.kiosk-frame`, rendered once per page load),
  and the countdowns are a fixed `data-deadline` that `static/kiosk/countdown.js` counts down.
  `kiosk/tests/test_stable_panel.py` guards order, pay and settings. Still never key anything on
  "the panel HTML changed" - it also changes with every tap.
- **A poll's answer that a tap has overtaken is dropped** (`panel_stable_swap.js`, `panel_scroll.js`): the tap
  sets `data-tap-pending` on `#panel`, no poll is sent while it waits, and one already under way is not swapped
  in - it showed the screen before the tap for a moment (buttons flashing during a brew).
- **The wait screen is rendered once and handed out for `KIOSK_WAIT_CACHE_SECONDS`** (`kiosk.views._render_panel`,
  per mode and language, per worker): 460 ms of server time a poll became about 75 on the Pi 3. Only while
  nothing else is going on (`_only_waiting`); the card tap, the line and the brew are still looked at on every
  poll, so only what stands around the screen (reader, machine state) may show up to that much later. Off in
  tests, so each poll there is its own render.
- **cog draws the whole screen anew for every frame of anything that moves**, about 1-1.5% of a core per frame
  a second (Pi 3, 2026-12-30): the wait GIF's 12 a second cost 20%, the clock's one 9% - and the red device
  alarm, a smooth fade at 60, cost 29% for as long as it was up. Hence its `steps()`. Count frames before
  adding anything that moves to a screen that stays up. An own layer for the GIF (`will-change`) saved 8-10
  points and was left out: layers are what Chromium crashed tearing down.
- **The QR modal lives outside `#panel`** so the poll can't wipe it mid-scan - so nothing
  removes it either. `panel.html` renders `data-panel-key="<state>:<uid>"` and
  `panel_modal.js` closes the modal when that changes (auto-logout, next member's card).
- **The ranking and the pillory are optional** (`dashboard.models.KioskBoards`, dashboard →
  System): personal data at a workplace, so a new device starts with both off and migration
  0005 keeps them on only where members existed. `kiosk_views()` is the ranking screen's tabs;
  empty hides the nav button (`#panel-state`'s `data-ranking`, read by `nav_state.js` on every
  poll) and the podium medal after an order. **Tests that use the ranking switch it on** in
  `setUp` - the test database starts as new as a fresh device.
- **Tapping a nav button logs the session out** (`views.nav` → `_reset_session_state`). To
  reach a logged-in Settings screen in a test: choose the mode first, *then* create the
  `NfcScan`. `NfcScan.uid_as_int()` is little-endian - `"AABBCCDD"` is member `0xDDCCBBAA`.

## Everything goes through Caddy

Only `caddy` publishes ports (`docker-compose.yml`): **443** for the network and
**127.0.0.1:8443** for the kiosk's own browser. `web:8000` is reachable from the compose
network only - `curl localhost:8000` on the device finds nothing.

- **`/kiosk/` exists only on 8443.** Caddy answers it with a 404 on 443, which is the whole
  of the "kiosk only from the device" guarantee - there is no check in Django. Links meant
  for phones come from `coffee.network.public_base_url`, which drops the request's port
  behind Caddy: a QR code carrying `:8443` would point at a port no phone can reach.
- **Certificates and the Caddyfile are written by `dashboard/tls.py`**, never by hand
  (`data/tls/`, mounted as `/tls`). Caddy runs with `--watch` but only reloads when the
  *parsed* config changes, so the files it loads are named after their own hash
  (`live-net-<hash>.crt`) - a new certificate under an old path would simply be ignored.
- **`data/tls/` holds the device CA that phones have installed.** `install/src-filter.txt`
  keeps the installer's rsync from deleting it; losing it means every phone has to trust a
  new one. The CA is created once; `ensure_tls` (migrate, and the backup loop) only
  re-issues the leaf certificates.
- On the device, talk to the app as `curl --cacert /opt/coffeepy/data/tls/ca.crt
  https://localhost:8443/...`. The kiosk's cog trusts the CA through the system's CA store,
  which only root may write: `coffeepy-ca-trust.path` watches `data/tls/ca.crt` and copies it
  there on every change (the CA only appears at the stack's first start, after the installer's
  services step). The Chromium session of a device without cog fills its own NSS store instead.

## Two languages

Every screen exists in German and English (`settings.LANGUAGES`). Which one a device shows is
its own cookie - the kiosk's DE/EN button, the switch in dashboard and portal - or else the
default chosen at setup (`DJANGO_LANGUAGE_CODE`, asked by `scripts/provision.sh`), never the
browser's language (`config/language.py`).

- **msgids are the English text.** Templates use `{% translate %}`/`{% blocktranslate trimmed
  with x=... %}`, Python `gettext`/`gettext_lazy`, never f-strings inside `_()`. A word with two
  meanings gets a context (`pgettext`): "Order" is *Bestellen* on the kiosk but *Reihenfolge*
  in the payment-method form.
- **After changing any marked string:** `manage.py makemessages -l de --no-location
  --ignore=.venv/* --ignore=static/* --ignore=staticfiles/* --ignore=nfc-cardreader/*
  --ignore=scripts/* --ignore=.claude/*`, translate what is new **and every entry it marks
  fuzzy** - its guesses are wrong ("Restarting" became "Start") - then `compilemessages -l de
  --ignore=.venv`. The .mo is committed; `coffee/tests/test_translations.py` fails if it lags
  the .po or anything is untranslated. German says "du", like the English copy's tone.
- **German formats numbers with a comma.** Anything a program reads back - `<input value>`,
  `data-*`, inline `<script>`, CSS widths - needs `|unlocalize` / `{% localize off %}`
  (`json.dumps` output is safe). The kiosk's pay view accepts "1,50" for that reason.
- **Text that is stored is stored in English** and translated where it is shown: the thank-you
  message lives in the session, the alt-card error in the database (read by kiosk, dashboard
  and portal, each in its own language). "Cash" is data too - show it via `|method_label`.
- The kiosk's language button is a GET, not `set_language`'s form: a csrf token would make the
  wait screen differ per poll (see above). **The wait screen comes in both languages at once**
  (`kiosk/_wait.html`, rendered per language by `_wait_variants`, stacked in one grid cell): its button
  only moves `.kiosk-frame`'s `data-lang`, relabels the page from the texts index.html carries for every
  language, and saves the choice with `?to=` (204) - no wait, no swap, the GIF runs on. Elsewhere the
  button swaps only `#panel` through htmx and relabels the rest of the page in place
  (`kiosk.views._page_texts`, `static/kiosk/language.js`) - a page load per tap was a navigation, and a
  few taps in a row crashed Chromium. So **index.html takes every text from `_page_texts`**
  (`test_language` checks that), and a test that counts something on the wait screen counts it twice. Relabelling changes text only: setting
  `<html lang>` crashed the renderer 7 times in 8 switches on the Pi, the nav icons' `alt` 2 in 8,
  text alone 0 (2026-11-01) - both rebuild layout.

## Maintenance screen

`install.sh` and the update watcher write their progress to `data/maintenance/status.json`
(`install/maintenance.sh`); Caddy serves it itself, so the kiosk's `maintenance.js` can read it
while the app is down, and covers the screen with "We'll be right back" until it is over. Caddy
answers 502s with `data/tls/maintenance.html` (both languages, rendered by `dashboard/tls.py`).
The overlay also comes up when six panel polls in a row get no answer - counted from htmx's
`sendError`/`responseError` only: a nav tap aborts the running poll (`hx-sync`), htmx reports that
as unsuccessful too, and a few quick taps once put the overlay up, which swallowed the next taps
and reloaded the page ("only every second tap works").
A new installer step or watcher phase needs a label in `kiosk.views.MAINTENANCE_STEPS`; the
installer's rsync keeps `data/maintenance/` (`src-filter.txt`) or it would delete the status
mid-run.

When the status ends, the kiosk reloads - so **every container restart belongs inside the
maintenance window**. A `compose up` after it (the provisioning tool once had one) hits the
freshly reloaded page: its HTML arrives, its CSS and scripts don't, and without htmx nothing
ever reloads it. `install.sh`'s verify step recreates the containers for that reason; the
inline script in `kiosk/index.html` is the safety net.

## Backups go to one USB stick

The web container can't touch block devices, so `install/storage_helper.py` does, on the host
(`coffeepy-storage.service`), and talks to the dashboard through files in `data/storage/`:
`status.json` (what's plugged in), `requests/*.json` (format/adopt/eject/forget), `device-id` and
`stick.json` (the one stick this device backs up to). `coffee/backups.py` is the app side.

- **Only the stick in `stick.json` is ever written.** Its metadata must carry this device's
  id *and* that stick id - an older stick of the same device is read-only. The mount point
  is a plain directory on the SD card while no stick is in; anything that writes there
  without checking the metadata first fills the card instead.
- **The stick reaches the containers through an `rslave` bind of `/srv/coffeepy-usb`**
  (`docker-compose.yml`) - a stick plugged in after the container started still shows up.
- **`pg_dump`/`pg_restore` in the image are newer than the server** (17 against 16). A 17 dump
  has `SET transaction_timeout`, which 16 rejects; `backups.restore_database` filters it. A restore
  is one psql transaction (drop + load): a broken backup rolls back instead of leaving an
  empty database - which is exactly what happened once with a two-step restore.
- A restore replaces the dashboard logins and sessions too - the restoring admin may be
  logged out afterwards.

## The coffee machine is optional

`coffee-machine/` is a second bridge next to the card reader's: one machine over MQTT (`coffeemachine/#`,
the contract in its README), a JURA over Bluetooth LE today. It runs on every device and idles until
dashboard → Coffee machine names one (`dashboard.models.CoffeeMachine`, sent as the retained
`config`); with "none" the kiosk books from the tally alone, as it always did. Nothing outside the
bridge talks to the machine: `mqtt_listener` keeps `coffee.models.MachineStatus`, the web processes
send commands with one publish each (`coffee/machine.py`), and every page reads the row.

- **Bluetooth is the host's BlueZ, over `/run/dbus`** - the container needs no privileges. It is off on
  a CoffeePy device: the storage helper's `bluetooth` request switches the service on and records it in
  `data/storage/bluetooth.json`, which `install.sh` reads so the next update doesn't switch it off
  again. The Pi's own radio is also off in the firmware (`dtoverlay=disable-bt`); using it takes that
  line out and a restart (`reboot` request). A USB stick needs neither - and had the range the Pi 3's
  antenna didn't (-95 dBm at the test site, the laptop -82).
- **What the JURA does was measured, not read** (an E6 with a Smart Connect, 2026-11-06; frames in
  `coffee/tests/test_machine_bridge.py`): the key in the advertisement changes, py-jura 0.2.1 waits for
  the wrong statistics "ready" byte, there is **no working cancel** - the keys are locked instead, and
  the lock drops by itself within ~40 s of a lost connection. Never write to the UART tunnel
  (5a401625) unframed: it made the dongle change its key. A brew or a lock needs someone with a cup at
  the machine - ask first.
- The bridge's logic that decides anything (`codec.py`, `policy.py`, `ha.py`) imports neither bleak nor
  py-jura, so the app's tests import it from `coffee-machine/` directly.
- **"My coffees"** (`coffee/slots.py`, `MemberSlot`): up to three slots a member sets at the kiosk (Settings →
  My coffees) or on the phone - sort, strength, water, temperature within the product's `recipe` (what the
  bridge reports from py-jura's definition), and n cups in a row into one jug. The bridge runs the n cups
  itself (`policy.BrewChain`: the next once the machine is idle and says `coffee_ready`), one dispense row
  and one order per cup, at the sort's price - a cup that fails ends the chain. With the sorts hidden behind
  the slots, a slot is what is preselected: the auto-checkout must never book something out of sight.
- **Its picture** (`coffee/machine_image.py`): the drawing of its JURA line, found from py-jura's model name
  (`static/machines/`, drawn by `scripts/make_machine_images.py` - `test_machine_image` compares the files with
  the script), or the admin's photo, kept in the database (a backup carries it). The image has no Pillow: the
  dashboard's page downsizes the photo in the browser, the server only checks type and size. It is served at
  `/machine-photo/<digest>.<ext>` without a login - the kiosk's machine modal on 8443 needs it too. Only where
  the machine's state is (dashboard, the kiosk's modal), not on the brew or order screens: the user didn't want it there.
- **One line for the machine** (`coffee/turns.py`, `MachineTurn`): every brew for a member - kiosk or phone
  (portal → Order a coffee) - takes a turn; the first one while the machine is free is called and has
  `TURN_SECONDS` to press Start, at the kiosk after a card tap or on the phone. Free products wait while
  anyone is in line. `turns.advance` moves it on every kiosk poll (one query while empty - keep it so),
  every phone poll and in the listener; the kiosk's wait screen shows numbers only, names are for the
  members' phones. A brew from the phone is `MachineDispense.SOURCE_PHONE` and booked like a kiosk one.

## Django traps that already cost time here

- **`{# … #}` is only a comment within one line.** Django's lexer runs without `DOTALL`, so a
  multi-line one renders as literal text on the screen. Use `{% comment %}`.
- **Background threads need `TransactionTestCase`** and their own connection cleanup
  (`connections.close_all()` in a `finally`) - see `dashboard/import_jobs.py`.
- **Several gunicorn workers** (`GUNICORN_WORKERS` in `.env`, read by `docker-compose.yml`; the
  provisioning tool picks it by the Pi's RAM), so module-level state is per-process and
  useless for anything the browser polls. The legacy-DB import writes its progress to a JSON
  file (`settings.IMPORT_STATUS_FILE`) for that reason - and also because the import runs in
  one big transaction, so progress written to the *database* would only appear once it ends.

## Legacy data

V1's sources (Tkinter GUI, Flask dashboard, `lib/`) were removed from this repo when V2
landed - they are in the git history only. What still matters is its SQLite database,
because `import_sqlite` reads it. That schema is not obvious and it is the source of a
whole class of bugs:

- `coffee_order` has **no coffee-sort column**. The sort only exists inside the free-text
  `order_info` as `"Ordered ID [<rowid>]"`, where the rowid indexes `coffee_sorts`. Drop it
  and the statistics page's distribution and price-trend charts go empty.
- Today's kiosk writes `"Ordered [<pk>] <name>"` - a *Django* pk. The `Ordered ID` prefix is
  what tells legacy rows from current ones (`backfill_order_sorts` relies on it).
- `import_sqlite` is **not idempotent**: coffee sorts and members are matched by name/uid, but
  orders and payments are inserted unconditionally. Re-importing duplicates history. Use
  `--purge` (or the dashboard checkbox) to start clean, or `backfill_order_sorts` to repair
  existing rows without re-importing.
- Legacy timestamps are local wall-clock strings; `_parse_datetime` makes them aware in
  `TIME_ZONE`. Statistics that group by hour or weekday must use `ExtractHour` /
  `ExtractIsoWeekDay`, which convert to local time - grouping raw UTC is off by an hour.

## Provisioning tool

`scripts/provision.sh` is how a Pi is normally set up and reconfigured: it asks for everything
that goes into `/opt/coffeepy/.env` and runs `install.sh` over SSH. **It has to follow every
option the app or the installer gains** - otherwise the new option exists, but nobody can set it:

- a new `.env` setting → `build_env` (and `load_existing`, so a re-run keeps it), an entry in
  the settings menu (`step_settings` + `edit_setting`), `ANSWER_KEYS` + the header comment, the
  settings table in both manuals, and `.env.example`;
- a new `install.sh` flag or step → `step_install` (flags), `step_percent`/`step_label`, the
  installer's `step_weight`, and a kiosk label in `MAINTENANCE_STEPS`;
- every text through `t "English" "Deutsch"` (German with "du"), validators included.

Test it for real: interactively in tmux (`tmux send-keys`, `capture-pane`) against the test Pi,
and `--answers FILE --unattended` for the scripted path. It must stay sourceable - the manual's
screenshot tooling draws single screens with its functions.

## Installing on the device

Trying something on the real test Pi (deploy, screenshots, the kiosk's browser, load and
page timings, update bundles) goes through the `pi-device` skill in `.claude/skills/`. A larger
change to the update path (PostgreSQL version, watcher, recovery, data migrations) is only done
after the `upgrade-test` skill's full run: the Pi downgraded two releases, updated hop by hop
through the real mechanism, every hop checked for lost data.

`install/install.sh` turns a plain Raspberry Pi OS Lite into the kiosk. It replaced both a
two-phase setup script and a pi-gen image build; what those cost us is worth keeping in
mind before changing it:

- **Package names have to be checked against Raspberry Pi OS, not Debian.** No `chromium`
  in Raspbian (it came from the Raspberry Pi archive), no `docker-compose-v2` anywhere
  (hence the pinned, checksummed plugin binary), and the "pix" boot splash is
  `rpd-plym-splash`. The installer therefore verifies every package *before* installing
  any of them - a wrong name half-way through leaves a half-configured device.
- **The AP step comes last and asks first.** It takes the Pi off the network the earlier
  steps need, including the SSH session it is probably running in.
- **Steps are recorded in `/var/lib/coffeepy/install-state`** so a re-run resumes.
  `--dry-run` prints the whole plan and touches nothing; with `--only` it runs without root.
  Sourced, the script defines its functions and runs nothing (`coffee/tests/test_installer.py`).
  Those two are the only ways to test changes to it without a Pi.
- **Beware `set -o pipefail` in helpers**: `tr … | head -c N` fails when head closes the
  pipe, which is why `random_token` tolerates that status and then checks the length.
  Without `set -E` the ERR trap never fires inside a function, and a failure deep in a
  step exits with no explanation at all.
- The kernel's `pn533` driver grabs the ACR122U before pcscd can; `install/
  blacklist-coffeepy-nfc.conf` is what keeps the reader working. Commands to the reader
  itself (beep, LEDs - ACS's API manual, chapter 6) go through the PC/SC escape channel,
  which libccid refuses unless `ifdDriverOptions` is `0x0001` (the bridge's Dockerfile), and
  on Linux under `SCARD_CTL_CODE(1)`, not the manual's Windows 3500. The bridge turns the beep
  off that way. The red LED is the firmware's: it lights it while it polls for cards and puts it
  back on within a second of an LED command. So the bridge switches the firmware's polling off
  (PICC operating parameter) and polls the PN532 itself (`poll_cards`, `READER_LED=0`, the
  default) - pcscd never sees a card then, only the escape channel is used. A reader that won't
  take the setting is read the old way, through pcscd's `CardMonitor`.
- The DS3231 is read at boot by the kernel, but nothing writes it: the dashboard sets the
  clock from inside a container, and an offline box never gets the NTP sync that would
  trigger the kernel's own RTC update. `install/rtc_sync.sh` on a timer closes that loop -
  and deliberately only writes on a step of more than a minute, so the accurate RTC does
  not slowly inherit the Pi's own drift. It also reports the module's health to
  `data/storage/rtc.json` (`coffee/rtc.py`: the kiosk's red clock sign, the overview's
  "Clock module" row); "lost" - a flat battery - only clears once the RTC kept its time
  across a reboot, which is why it remembers the boot id it was lost in. A nearly flat battery
  (measured: 0.9V on a test module) is invisible to all of this: the DS3231 keeps its registers
  but its oscillator stands still without mains, and it doesn't set OSF either - it comes back
  with a valid, frozen time. Offline nothing can tell; the manual tells people what it looks
  like (the kiosk shows the time of the power cut). A clock that is
  *plausible but wrong* - the legacy device ran ten hours behind at the end - is
  `coffee/clock.py`'s job: the backup service's minutely `tick` puts it forward when it went
  back within a boot (`CLOCK_BOOTTIME`) or stands behind the newest audit entry, never back,
  and not at all once NTP set it (`"ntp"` in `rtc.json`). The container runs in UTC, so the
  clock is always set as a Unix time (`system_clock.set_system_epoch`) - a local wall-clock
  string handed to `date -s` used to set it off by the UTC offset.
- **`install/kiosk_watchdog.sh`** (a timer, every minute) restarts the kiosk session when
  `data/storage/kiosk-heartbeat` goes stale - the panel view touches it, at most every 30s per
  worker - and the stack when `/health/` stops answering. It stays out of anything with a
  maintenance status and gives up after three steps an hour, so a device a restart can't help
  isn't kept restarting.
- **The Raspberry Pi archive keys are SHA-1 signed**, and every modern verifier refuses
  them by default: debootstrap picks sqv over gpgv when only sqv is installed, and apt on
  trixie uses sqv outright - both then report the archives as unsigned. The fix is a
  Sequoia policy file re-enabling SHA-1 (`SEQUOIA_CRYPTO_POLICY`), not `[trusted=yes]`;
  the signatures are still worth checking.
- **The offline bundle and the installer share their inputs on purpose**:
  `install/packages.txt` and `install/versions.env` are read by both, so a bundle can
  never carry a different Compose version or package set than the installer expects.
  `scripts/build_offline_bundle.sh` resolves the packages inside a container of the
  *target* architecture with the Raspberry Pi archives configured - the only place those
  names resolve the way they will on the device.
- **NetworkManager owns WiFi on bookworm/trixie**, also on Lite. For the AP, wlan0 has to be
  unmanaged *and* the radio switched on through `nmcli` - NM keeps its own "WiFi off" state
  (the default when the Imager set up no WiFi) and re-applies the rfkill block every boot.
  Enabling systemd-networkd also enables its wait-online, which then stalls boot by two
  minutes, and NM's own wait-online costs ~30s on a box without uplink - `docker.service` is
  ordered after `network-online.target`, so both are disabled. The Imager's cloud-init is
  switched off too (it waits for the network on every boot), and the journal is made
  persistent: Raspberry Pi OS keeps it in RAM, so a slow or crashed boot left no trace.
  NM also runs with netplan here and, for every connection it knows, writes netplan YAML
  and runs `netplan generate` plus a daemon-reload (~4s each): the installer keeps Docker's
  interfaces away from NM and turns netplan's connections into NM keyfiles
  (`quiet_networkmanager`; the YAML goes to `/etc/netplan.coffeepy-bak`). One generate per
  boot is left - NM does that with no YAML at all. A drop-in setting NM's `unmanaged-devices`
  must use `+=`, or it silently replaces the access point's `wlan0` entry.
- **Boot time is CPU, not waiting.** `systemd-analyze blame`/`critical-chain` and the
  containers' start times say where it goes. Only the `migrate` service runs
  `manage.py prepare` (migrate, admin, TLS - one Django process; the others set
  `COFFEEPY_PREPARE=0`), because each Django start costs seconds on a Pi 3. That also took
  away an accidental safety net: after a power cut Docker restarts every container at once,
  `depends_on` or not, while PostgreSQL is still recovering - and a long-running process has
  to survive that itself. The MQTT listener keeps the reader status until the database takes
  it (`ReaderStatus`); before, a status that arrived too early was lost and the kiosk said
  "card reader not available" with a working reader. It also compares its last status with the row
  every 30s: a reset, restore or import replaces the database under it, and the bridge only
  reports a change (the reset itself leaves `NfcReaderStatus` alone - `coffee/purge.py`). Starting the
  browser (Chromium then) in parallel with the stack was tried and measured: both slowed down by half a minute and
  the box went into swap, so the kiosk waits for `/health/` first. Measure from the
  device's journal, not by polling it over SSH - that alone slowed a boot by 30s.
  Chromium waited 25s at every start for the XDG desktop portal (no desktop, so its
  GTK backend dies and the portal sits out D-Bus's timeout): the installer masks the portal
  globally - look for a pause in the journal before blaming the CPU.
- **The kiosk's night rest** (dashboard → System, `dashboard.models.NightPolicy`) is carried out
  by the kiosk session, not the app: `dashboard/night.py` writes `data/storage/night.json` (on save
  and in every `tick`, so a restore catches up), and `install/kiosk_night.py` - stdlib, the host
  has no Django - mirrors its `is_night`; keep the two identical (`test_night` compares them).
  The file carries `TIME_ZONE`, because the host's own zone may be UTC. At night the session
  (`install/kiosk/cog-session`) ends cog and takes the display's signal down through the framebuffer
  (`/sys/class/graphics/fb0/blank` = 4, writable for group video by `install/99-coffeepy-display.rules`) -
  `setterm --blank force` alone left it on now and then, a black screen with its backlight lit all night
  (2026-11-23); check `/sys/class/drm/card0-HDMI-A-1/dpms` = `Off` and the HDMI CRTC's `active=0` in
  `/sys/kernel/debug/dri/0/state`, a KMS screenshot only shows the last buffer. With `follow_machine` the night
  is also on while the coffee machine is switched off: the bridge's state carries `missing_since`, believed while
  the bridge keeps saying so (`BRIDGE_FRESH_SECONDS`), dark after `MACHINE_OFF_SECONDS`; the listener writes
  night.json the moment it changes, and the session asks every 10 s while dark (the bridge looks for a machine that is
  gone with short scans every `ABSENT_PAUSE`: the radio sticks at scan starts) - measured 16-22 s from the
  machine back to the kiosk. Trouble with the radio is not the machine coming back: a machine gone ten minutes
  before it began stays "off" through the first ten minutes of it (`RADIO_GRACE_SECONDS` in the bridge), and a
  Bluetooth reset by the storage helper only moves `machine_off_since` once a second one in a row failed
  (`RADIO_DEAF_SECONDS`, `failed_resets`) - each reset used to light the kiosk for five minutes, at night too. The watchdog leaves the kiosk alone then, and also a browser
  younger than its stale limit (the morning's, with the evening's heartbeat). Taps at night are
  never booked: `kiosk.views.index` starts every page load at the newest scan. Measured on the
  Pi with Chromium: dark within 4s of the night's start, polling 28s after the morning's.
- **The AP's channel is picked at every hostapd start** (`install/ap_channel.sh`, an
  `ExecStartPre`): as an access point the radio only hears its own channel, so the scan has
  to happen before. Transmit power needs no setting - the Pi 3 already runs at the
  regulatory maximum (20 dBm in DE); `iw` lives in `/usr/sbin`, not in a user's PATH.
- **Since trixie `docker` (the client) is the separate `docker-cli` package**, only a
  Recommends of `docker.io`, and the installer runs with `--no-install-recommends`.
- **`/tmp` is a RAM-backed tmpfs** on trixie (and Fedora) - half the RAM (`df -h /tmp` on the
  device). An update bundle with its images is bigger than that on a Pi 3 (`ls -l` the output of
  `build_update_bundle.sh`), so neither `build_update_bundle.sh` nor `update_watcher.py` may stage
  it there.
- **Updates are signed, checked, and only go forward** (`install/update_watcher.py`): the bundle's
  `manifest.json` is signed with the key from `scripts/update_signing_key.sh` (public half in
  `install/update-signing.pub`, installed to `/etc/coffeepy/`), names the platform, the space
  it needs and every file's checksum. Before an update the database goes to the SD card
  (`data/updates/pre-update/`, never the backup stick) and the running images are tagged
  `:coffeepy-previous-*`; if `/health/` doesn't answer afterwards, all of it goes back. Once it
  does, those copies are deleted - there is deliberately no rollback by hand: a version that came
  up is fixed by the next update. The one way back the version check lets through - not offered
  anywhere, just not refused - is a pre-release (SemVer with a `-`) to a release of its major
  version (`back_to_release`); migrations the release doesn't know are reversed by the running
  image first (`migrate_back`, after the dump: one that can't be reversed costs a rollback, not
  data). A power
  cut mid-update is caught at the next boot: every step goes into `data/updates/journal.json`
  before it changes anything, `coffeepy-update-recover.service` (before the stack) puts the old
  version back and the bundle into `incoming/` again - at most three attempts. The dump is
  gzipped plain SQL and checked for pg_dump's closing line before anything relies on it: psql
  commits a dump cut off mid-data (measured), so `load_database` only sends `COMMIT` after the
  whole of it. Files the next boot needs are replaced atomically (`write_file`, `replace_dir`). A new
  `.env` setting reaches existing devices through `env_defaults` in the manifest (taken from
  `.env.example`). The watcher runs `install.sh --only=hardware,services,kiosk` itself, with
  `COFFEEPY_FROM_WATCHER=1` - then it must not restart the watcher, not touch the
  maintenance status (it is the watcher's), not re-pin the display mode (only provisioning
  knows it) and find the kiosk user without `SUDO_USER` (root's service has none, and there is
  no `pi` on a current image). Until `--only` took a list, those steps never ran at all. A device can
  trust its own key instead (`/etc/coffeepy/update-signing.own.pub`, from `provision.sh`; no
  update replaces it) or check nothing (`UPDATE_VERIFY_SIGNATURE=false`).
- **The host's OS is updated by OS bundles** (`scripts/build_os_bundle.sh`, `"kind": "os"`): no
  images, no rollback, the packages are whatever the operator lists (the update page offers the
  device's `os-packages.txt`). The only code that installs them is `install/os_update.sh`, copied
  *into* the bundle and signed with it. The one other way packages get onto a device from an
  upload is an app bundle built `--with-os-packages`: just `install/packages.txt`'s set, through
  `install.sh --only=packages` - keep it at those two. Its forward check is against `os-installed.json`, not the app's `installed.json`; a power
  cut in it is finished by `dpkg --configure -a` at boot (`recover_os`), never retried by itself.
- **SSH is off after the installation** (`install.sh` step `ssh`, unless `--keep-ssh`); the
  dashboard's System page switches it through the storage helper. Provision the test Pi with
  `SSH_AFTER_INSTALL=on`, or the next deploy finds no way in.
- **Which code runs is `coffeepy-version.json`** (`scripts/write_version.sh`: GitVersion's
  SemVer from `GitVersion.yml` - the release workflow hands it in as `COFFEEPY_VERSION`, a local
  `gitversion` is asked, else git describe - and the commit), git-ignored and written into the tree by everything that builds or ships it -
  the image has no `.git`. The dashboard's version list (`dashboard/versions.py`) adds what
  the host's update watcher sees in `data/updates/system.json`: OS and each container's image
  id - the only thing that tells two untagged builds apart. A new way of building or
  shipping the tree has to call `write_version.sh`, or the device reports "dev". Every page
  shows it (`config.context_processors.version`: dashboard navigation, portal, the kiosk's
  admin QR codes) - constant per build, so the kiosk's wait screen stays byte-identical. A
  SemVer may carry `+metadata`, which an image tag can't: the release workflow swaps it for `-`.
- **One thing at a time:** update, restore and import check each other through
  `data/maintenance/status.json` (`restore_jobs.maintenance_active`, the watcher's
  `other_maintenance`).
- **Current Raspberry Pi OS drives HDMI through KMS**, where `hdmi_group`/`hdmi_mode`/
  `hdmi_cvt` are ignored. A panel with no usable EDID (the documented 1024x600 one) stays
  black unless the mode is forced with `video=` on the kernel command line.
- **What the device needs is measured, not guessed** - the manual's "What the device needs"
  has the numbers (Pi 3, 1 GB, 2026-10-29): about 530 MB RAM in use plus 340 MB in zram swap,
  so nothing under 1 GB works; the kiosk's browser is most of the CPU (cog 24% of a core on the
  wait screen, Chromium 44% - 2026-11-07; the manual's numbers are still Chromium's). `resources.sh`
  (pi-device skill) measures per process group; mind the ranking screen's 30s idle return
  when measuring it. Every `docker compose build` leaves the replaced image dangling, a few
  hundred MB each - `install.sh`'s image step and the update watcher prune them (only
  dangling ones: the old version's images stay tagged until its successor came up).
- **`CmaFree` is not the GPU's free memory.** The kernel lends the 256MB CMA area to ordinary
  movable memory, and on a 1GB Pi under pressure it is always near zero. What the GPU holds is
  `/sys/kernel/debug/dri/0/bo_stats`: 12MB on the wait screen, about 19MB on the ranking.
- **The ranking's animations are GIFs, not videos** (`scripts/make_podium_gif.py` `save()`). They
  were lossless VP9 for a while - about 14% less CPU in Chromium - but cog (WPE WebKit, through
  GStreamer) drew every video on the Pi 3 squeezed, with a green bar beside it: 4:4:4 and 4:2:0
  alike, padded to multiples of 16 or not (KMS screenshot - WebDriver's own screenshot showed it
  right, so check the display itself). It also cost 1.5 cores against a GIF's 0.55 on top of the
  wait screen, and the first video of a page waited ~4s for GStreamer to start. So no `<video>`
  on the kiosk. `kiosk/index.html` holds the four GIFs, so the stage never waits for one.
- **The kiosk's browser is cog (WPE WebKit), straight on the display through DRM/KMS** - no X, no
  window manager (`install/kiosk/cog-session`, started by the autologin shell on tty1 through
  `kiosk/bash_profile_kiosk`). It replaced Chromium on 2026-11-07, after the same UI tests with the
  same touches on the same Pi 3 (`kiosk-ui-test.sh`, `kiosk-machine-test.sh`): Chromium 8 renderer
  crashes in 9 rounds, cog none in 13; CPU 24% of a core against 44%, memory about the same, the
  kiosk polling ~13s after a session start instead of ~45s. What it took:
  `-O renderer=gles` (cog picked the plain modeset renderer and crashed at its first start); the
  CA in the system store (above); GIFs instead of videos (below). cog does **not** reload after its web process dies: it prints "Crash!: The renderer
  process crashed" and shows its own error page - the session reads its log every 2s and starts
  cog afresh (seconds, not Chromium's minute). It does the same for a cog that never polls
  (`KIOSK_LOAD_SECONDS`), and the loop restarts one that exits; its events also go to the journal
  (`journalctl -t coffeepy-kiosk`). **A cog started outside the tty1 session needs a runtime
  directory of its own**: systemd removes `/run/user/<uid>` ~10s after that user's last session
  ends - an SSH command, say - and cog, whose sockets live there, then ends with SIGABRT
  ("eglReleaseThread" on the way out). That looked like a cog crash for a day (2026-11-07);
  `kiosk-browser.sh on` gives WPEWebDriver `/run/coffeepy-wd`. A device updated by app bundles has no cog
  until an OS bundle (or an app bundle built `--with-os-packages`) brings it: `bash_profile_kiosk`
  keeps such a device on the Chromium session, and the installer replaces the old `.profile` block
  (`kiosk_profile`). Testing: `kill -SEGV` does nothing to a WPEWebProcess - JavaScriptCore handles
  SEGV itself - use `kill -9` to play a crash. There is no X to ask for a screenshot: ffmpeg's
  kmsgrab reads the scanout buffer, which is VC4-tiled, and `kms_untile.py` (pi-device skill)
  reorders it; the tests drive cog through WPEWebDriver and a uinput touchscreen (`wd.py`).
- **Chromium (the session of a device without cog), the Pi 3's GPU has 256MB (CMA), and GPU rasterization fills it with GIF frames**:
  Chromium keeps every decoded frame of an animated GIF as a texture, the ranking's GIFs
  are 120-160 frames of ~1MB, and the GPU process then dies (`dmesg`: "Failed to allocate
  from GEM DMA helper", `gpu-recent-crash-count` in its arguments). Hence
  `--disable-gpu-rasterization` in `install/kiosk/openbox-autostart`. A new long animation
  is worth a look at `/sys/kernel/debug/dri/0/bo_stats` on the device while it plays (with
  GPU rasterization on - off, as it is, the GPU stays near 20MB).
- **Chromium (devices without cog): after a power cut, its network service crashes at its first start** ("Network service
  crashed or was terminated" in `$XDG_RUNTIME_DIR/chromium.log`; three times in three tries; once
  also after a clean reboot, when the night rest had delayed the start - never after a killed
  browser), the kiosk's page load dies with it and Chromium
  stays on `about:blank` - a white screen, the app answering. The root cause is inside
  Chromium; `install/kiosk/openbox-autostart` restarts a browser whose kiosk hasn't polled
  within `KIOSK_LOAD_SECONDS`. Reproduce with `sync; echo b > /proc/sysrq-trigger`.
- **Chromium (devices without cog): its renderer crashes in about one page load in ten** ("Aw, Snap!", error code 11 -
  Chromium 156.0.8078.73-1~deb13u1+rpt1, measured 2026-10-31: 3 in 40 reloads, 4-5 in 30
  maintenance cycles). Every crashpad dump (`~/.config/chromium/Crash Reports/pending/`) has the
  same frame - a null pointer (fault address 0x8) in `blink::FragmentData::SetLayer`, called from
  `LayoutBoxModelObject::WillBeDestroyed` < `Element::DetachLayoutTree` < `Document::Shutdown` <
  `FrameLoader::DetachDocument` < `FrameLoader::CommitNavigation`: Blink falls over tearing down
  the page it leaves. Chromium's own omnibox popup crashes the same way, so it isn't our page;
  the kiosk's `location.reload()` after every update, restore or install is just where it shows.
  Taking the layout down first (`display: none`, two frames, then reload) did not help.
  `install/kiosk/openbox-autostart` therefore watches for new dumps every 2s and presses F5
  (`xdotool`, in `install/packages.txt`) - or, on a device that has no xdotool yet (packages
  only come with an OS bundle or an app bundle built `--with-os-packages`), restarts Chromium; the kiosk is back 10-25s later instead of
  after the watchdog's ~4 minutes. Symbols: `apt-get download chromium-dbgsym` (same build id
  as `/usr/lib/chromium/chromium`), unpack with `dpkg-deb -x`, `addr2line -f -C -e` the
  `.debug` file with the offsets from the dump. Recheck with every new Chromium.
  The same teardown runs when htmx swaps a differing panel: while the order, pay and settings
  screens changed on every poll (countdown, csrf token), sitting on them crashed it 3 times in
  8 × 25s (2026-10-31; some dumps a few instructions further on, `+0xe3f1058`, fault 0x18 - the
  same function); byte-identical, 0 in 16. Hence the rule above. **The same goes for anything that
  tears a layout down in the kiosk page**: the on-screen keyboard rebuilt all its keys on Shift
  (a crash per Shift) and was a page of its own (a crash on the way there or back) - now it is an
  overlay that is always laid out and only made visible (`static/kiosk/osk.js`); the settings
  screen's touch moved the rendered deadline, so the poll swapped the panel mid-edit; a pick on
  Order re-rendered the panel (10 crashes in 15 picks, measured) - now it answers 204 and the
  browser shows the pick. Mind `panel_stable_swap.js` there: a response that swaps nothing must
  not become its "last response", or the next poll looks new and swaps anyway (it did, after every
  pick). Build once, change text and attributes, hide with `visibility`, never navigate. And no
  `<select>` on the kiosk: its dropdown is a popup window, which under Openbox nobody could pick
  from - choices are tiles (radio buttons, highlighted with `:has(:checked)`). Nor a list that has
  to be scrolled: a swipe and then leaving the screen crashed it 2 times in 8 - more coffee sorts
  than fit (`kiosk.views.SORTS_WITHOUT_SCROLL`) come in pages, stacked in one grid cell and
  switched by `visibility` (`static/kiosk/sort_pages.js`).

## Every PR is audited

CI's `audit` job fails on every known vulnerability that an upgrade fixes (Dependabot's weekly
PRs keep it there, `.github/dependabot.yml`): `pip-audit` per
requirements file (`scripts/audit_python.py` tells fixable from not-yet-fixed) and Grype on
the two images this repo builds (`scripts/audit_images.py`: a CPython finding that only a newer
Python *minor* fixes is a warning on the PR, not a failure - no dependency update can fix it, and
it used to turn every Dependabot PR red). Other people's images (postgres, mosquitto, caddy) are only
reported - their packages are theirs to fix - and pinned to exact versions that Dependabot moves
(not to digests: a `docker load`ed image has none, and the watcher's `:coffeepy-previous-*` tags
are made from the tag). What can't be fixed yet goes into `.grype.yaml` with its reason - and
whether the affected code is reachable from here at all - never silently: the CPython CVEs there
are fixed only in 3.15 or 3.16 - or on 3.14's branch but in no release yet - and Django 5.2 (LTS) supports up to 3.14. The images run Python 3.14 and
upgrade the base image's pip, because both lagged behind their fixes. Dependabot's ignore rules
for Docker images match `"*postgres"`/`"*python"`: it names them `library/postgres` in the
compose file, and a plain `postgres` let a PostgreSQL major through.
Django stays on its LTS release (`requirements.txt` `<6.0`, and an ignore rule for its majors): the
grouped weekly PR once widened the range to 6.1, which v2.0.2-v2.0.5 shipped.

## The device is offline

The Pi runs without internet, in a browser it never leaves. **Nothing may load from an
external host** - no CDN, no Google Fonts, no image hotlinked from anywhere. htmx and Chart.js
are vendored under `static/vendor/`; new images belong in `static/`.

Templates and static files are baked into the image at build time and `collectstatic` runs
there (`Dockerfile`), so **template or CSS/JS changes need a rebuild**, not a restart.

## Style

Comments explain *why*, not what - the existing ones are worth reading before adding more, and
matching their density matters more than adding your own. Lines run to ~120 characters. No
formatter is configured, so match the surrounding file rather than any tool's opinion.
