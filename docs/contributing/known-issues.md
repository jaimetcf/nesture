# Known Issues

Problems that exist today, are understood, and are deliberately left for a
later change. Each entry says what is wrong, why it does not hurt yet, and how
to fix it.

## Bugs found by the end-to-end tests

These were found by the [end-to-end tests](end-to-end-test-plan.md) and are
not fixed yet. Each is pinned by a test marked `expectedFailure`, so the suite
is green today and **turns red the moment a bug is fixed**; at that point
remove the marker from the test. Plan to fix each on its own branch.

### Buttons with a `name` are not sent when the form is submitted

**Where:** `nesture/static_src/js/nesture.js` (the handler that shows a spinner
on the submit button, around line 41).

**What happens:** on submit, the handler sets `disabled` on the submit button.
A disabled button is left out of the data the browser sends, so a form that
relies on the button's `name` arrives without it.

**Who is affected:**

- **Switching household** in the user menu: each household is a
  `<button name="household" value="...">`. The server gets no `household`,
  answers `400 Bad Request`, and the household does not change. Anyone who
  belongs to more than one household cannot switch from the menu (the list of
  households and the active one are shown correctly).
- **Regenerating the API key** on `/user/settings/` and `/user/add-device/`
  (`<button name="api_key_regenerate">`): `400 Bad Request`.

Forms whose buttons have no name (almost all of them) are not affected.

**Fix:** keep the button enabled until the browser has built the form data, for
example disable it in a `setTimeout(..., 0)` after the submit event, or copy the
button's name and value into a hidden input before disabling it. Then remove
the `expectedFailure` marker from `test_the_user_menu_switches_household`
(`e2e/e2e_households.py`) and `test_regenerate_the_old_style_key`
(`e2e/e2e_account.py`).

### A note can be dated in the future

**Where:** `core/models.py`, `Note`.

**What happens:** every other entry with a time or date (feedings, sleep,
diaper changes, temperature, weight, and so on) refuses a moment in the future
("Date/time can not be in the future."). `Note` has no such check, so a note
for tomorrow is saved. This is also the only way to put an entry at an
impossible time.

**Fix:** call `validate_time(self.time, "time")` in `Note.clean()`, as the other
models do. Remove the marker from `test_a_note_in_the_future_is_refused`
(`e2e/e2e_entries.py`).

### A child can be born in the future

**Where:** `core/models.py`, `Child`.

**What happens:** `birth_date` is not checked, so `2999-01-01` is accepted. The
child then has a negative age, which the dashboard and reports are not written
for.

**Fix:** validate `birth_date` (and `due_date`, which may be later than today
but not absurdly so) in `Child.clean()`. Remove the marker from
`test_a_birth_date_in_the_future_is_refused` (`e2e/e2e_entries.py`).

## Model changes without migrations (`makemigrations --check` fails)

Running

    python manage.py makemigrations --check --dry-run

reports that Django would create two new migrations, even on a clean checkout.
The differences predate the Nesture work (they were already present when the
project was forked from Baby Buddy) and none of the Nesture migrations
(`nesture/0037`, `0038`, `core/0042-0044`, `webhooks/0002-0004`) caused or
changed them. No data is affected: both are differences between what the models
say and what earlier migrations recorded, not missing tables or columns.

### 1. `core`: Meta options on five models

Django wants to add a migration (`AlterModelOptions`) for `BMI`,
`HeadCircumference`, `Height`, `Sleep` and `Weight`. The models declare
`default_permissions`, `ordering`, `verbose_name` and `verbose_name_plural` in
their `Meta`, while the migration history of these models does not record the
same options. For example, for `Sleep`:

    default_permissions: ('view', 'add', 'change', 'delete')
    ordering:            ['-start']
    verbose_name:        'Sleep'

Migrations only store options for the state they track, so this is a bookkeeping
gap: the database tables are right, and the application behaves correctly,
because it reads the options from the models, not from the migrations.

**Fix:** generate the migration (`makemigrations core`) and review that it only
contains `AlterModelOptions` operations. It changes no table, so it is safe to
apply on a database with data.

### 2. `nesture`: choices of `Settings.language` and `Settings.timezone`

Django wants an `AlterField` for both fields of the per-user `Settings` model.
Their `choices` are built when the code loads:

- `language` uses `settings.LANGUAGES`, which depends on the installed
  translations and on `LANGUAGE_CODE`;
- `timezone` uses the list of time zone names from the operating system's time
  zone database (`zoneinfo`), which differs between machines and changes when
  the database is updated.

Because the migration stores a literal copy of the list taken on the machine
where it was made (`nesture/0035_alter_settings_language.py` and the earlier
timezone migration), any other machine or Python build sees a "change". Choices
do not exist in the database, so nothing is altered when such a migration runs.

**Fix:** stop the choices from being recorded in migrations. The usual way is a
`choices` callable, or a small custom field whose `deconstruct()` omits
`choices`, so the migration state does not depend on the machine. Then make one
final migration to bring the state in line. Do not simply generate and commit
the migration as it is: it would embed one machine's time zone list and drift
again on the next.

## Consequences until this is fixed

- `makemigrations --check` cannot be used as a CI gate. If it were, it would
  fail on every run. A pull request that changes models must still be checked by
  hand: run `makemigrations --dry-run` and confirm that only the two items above
  are listed.
- When writing a migration with `makemigrations`, Django may include these
  unrelated operations as well. Remove them from the new file, or write the
  migration by hand (the step 3 and step 4 migrations were hand-written for this
  reason and because `makemigrations` stopped on interactive prompts).
