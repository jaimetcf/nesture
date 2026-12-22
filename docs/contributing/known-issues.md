# Known Issues

Problems that exist today, are understood, and are deliberately left for a
later change. Each entry says what is wrong, why it does not hurt yet, and how
to fix it.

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
