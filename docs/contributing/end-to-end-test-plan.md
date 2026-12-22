# End-to-end test plan

The end-to-end (e2e) tests drive a real browser (Chromium, through
[Playwright](https://playwright.dev/python/)) against a real Nesture server
and a real Postgres database. They click through the pages the way a family
does, so they catch what the unit tests cannot: JavaScript, styled form
widgets, redirects, emails and the way pages fit together.

They complement the [unit tests](development-environment.md#running-tests)
(`manage.py test`), which are fast and check the logic. They do not replace
them.

## Running them

One-time setup (Playwright is a dev dependency in the `Pipfile`):

```shell
pipenv install --dev
pipenv run playwright install chromium
```

Postgres must be running (`docker compose up -d`), as for the unit tests. Then,
from the project folder:

```shell
# All e2e tests (about 6 minutes)
python manage.py test e2e --pattern "e2e_*.py" --settings=nesture.settings.test --noinput --parallel 1

# One file, one class, or one test
python manage.py test e2e.e2e_signup --pattern "e2e_*.py" --settings=nesture.settings.test --noinput --parallel 1
python manage.py test e2e.e2e_households.MembersTests --pattern "e2e_*.py" --settings=nesture.settings.test --noinput --parallel 1
python manage.py test e2e.e2e_auth.LoginTests.test_log_in_and_out --pattern "e2e_*.py" --settings=nesture.settings.test --noinput --parallel 1
```

Always pass `--parallel 1`: the tests share one live server per class and one
database. The `--pattern "e2e_*.py"` is what finds them; the ordinary
`manage.py test` does not run them, so the unit test run stays fast.

Settings through environment variables:

| Variable               | Effect                                                        |
| ---------------------- | ------------------------------------------------------------- |
| `E2E_HEADED=1`         | Show the browser window instead of running headless.          |
| `E2E_SLOW_MO_MS=300`   | Slow every browser action down, to watch what happens.        |
| `E2E_TIMEOUT_MS=15000` | How long to wait for a page or element (default 8000).        |
| `E2E_SCREENSHOT_DIR`   | Folder to save a screenshot of the page of every failed test. |

## How they work

- `e2e/base.py` has `E2ETestCase`, built on Django's `StaticLiveServerTestCase`.
  It starts the server in a thread, opens one Chromium per test class and a
  fresh browser context per test (so cookies never leak between tests). Extra
  people (`self.new_page()`) get their own context, like another computer.
- The database is emptied after every test. A test makes the people and data it
  needs (`self.make_user()`, `self.make_child()`) and does not depend on the
  order of the tests.
- Email goes to Django's in-memory outbox, so tests read sign-up, invitation,
  reset and email-change links from `mail.outbox` and open them in the browser.
- Static files are served by their plain names (the production storage adds a
  hash the test server cannot resolve), so the JavaScript and CSS run as in
  the real app.
- The test settings turn on the same options the other tests use (default admin,
  sign-up). Tests that need other settings use `@override_settings`, for example
  `REQUIRE_2FA_FOR_STAFF=True` for the staff two-factor tests and
  `AXES_ENABLED=True` for the login lockout.
- Two-factor tests read the secret from the setup page and compute codes with
  `nesture.totp`, as an authenticator app would.

### Tests that pin a known bug

A test that shows a bug listed in [Known issues](known-issues.md#bugs-found-by-the-end-to-end-tests)
is marked `@unittest.expectedFailure`. The suite stays green, and when the bug is
fixed the test "unexpectedly succeeds" and fails the run: remove the marker
then. There are four such tests, listed below with a "bug" label.

### Adding a test

Add it to the file of its functionality (below), use the helpers in
`e2e/base.py`, make its data inside the test, and add a line to the tables
here. New file names must start with `e2e_` to be found.

## Coverage by functionality

Each table gives the test, what it checks, and where it is. The file is in the
`e2e` folder, the class and test name are those of the test method.

### Sign-up and email verification

File: `e2e/e2e_signup.py`

| Test (class `SignUpTests` unless noted)                                    | What it checks                                                                                                                                |
| -------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| `test_a_new_family_signs_up_and_logs_an_entry`                             | The whole path: fill the form, no account yet, open the emailed link, choose a password, household and owner created, add a child and a note. |
| `test_sign_up_is_linked_from_the_login_page`                               | The login page links to sign-up.                                                                                                              |
| `test_an_address_with_an_account_gets_the_same_page_and_a_different_email` | An existing address sees the same page and is emailed "you already have an account"; no second account.                                       |
| `test_a_weak_password_is_refused_and_a_good_one_accepted`                  | Password rules on the verification page; nothing is created until it passes.                                                                  |
| `test_mismatching_passwords_are_refused`                                   | The two password fields must match.                                                                                                           |
| `test_a_broken_link_says_so`                                               | A forged link shows "not valid" with a way to start again.                                                                                    |
| `test_the_link_works_once`                                                 | Opening the link again, in another browser, creates no second account.                                                                        |
| `test_required_fields`                                                     | The empty form is not submitted.                                                                                                              |
| `test_a_new_account_can_log_in_again_later`                                | After logging out the new user logs in with email and password.                                                                               |
| `test_sign_up_is_rate_limited`                                             | The sixth sign-up from one address gets "Too many attempts" (429).                                                                            |
| `SignUpOffTests.test_no_sign_up_when_it_is_switched_off`                   | With `SIGNUP_ENABLED` off: no sign-up page (404) and no link on the login page.                                                               |

### Login, logout and passwords

File: `e2e/e2e_auth.py`

| Test                                                             | What it checks                                                                    |
| ---------------------------------------------------------------- | --------------------------------------------------------------------------------- |
| `LoginTests.test_log_in_and_out`                                 | Log in, log out, and a protected page leads back to the login page.               |
| `LoginTests.test_log_in_with_the_email_address_in_any_case`      | The email address (any capitalization) works as the username.                     |
| `LoginTests.test_a_wrong_password_shows_an_error`                | A wrong password stays on the login page with an error.                           |
| `LoginTests.test_after_login_the_page_asked_for_opens`           | `?next=` is followed after login.                                                 |
| `LoginTests.test_login_page_links`                               | The reset and sign-up links on the login page.                                    |
| `LoginTests.test_too_many_wrong_passwords_lock_the_login`        | Six wrong passwords lock the account (django-axes), even for the right password.  |
| `LoginTests.test_the_admin_login_page_uses_the_normal_login`     | `/admin/login/` leads to the normal login (so the second step cannot be skipped). |
| `PasswordTests.test_reset_a_forgotten_password`                  | Reset email, new password, old password refused.                                  |
| `PasswordTests.test_reset_for_an_unknown_address_looks_the_same` | An unknown address gets the same answer and no email.                             |
| `PasswordTests.test_change_the_password_while_logged_in`         | The change-password page, then log in with the new one.                           |
| `PasswordTests.test_a_weak_new_password_is_refused`              | Password rules on change.                                                         |

### Two-factor login

File: `e2e/e2e_two_factor.py` (class `TwoFactorTests`)

| Test                                             | What it checks                                                                          |
| ------------------------------------------------ | --------------------------------------------------------------------------------------- |
| `test_set_up_and_log_in_with_a_code`             | QR code and key shown, code accepted, eight recovery codes, then login asks for a code. |
| `test_a_wrong_code_does_not_log_in`              | A wrong code stays on the code page and the session is not logged in.                   |
| `test_a_recovery_code_works_once`                | A recovery code logs in the first time and not the second.                              |
| `test_the_login_can_be_abandoned`                | Cancel on the code page returns to the login.                                           |
| `test_turn_it_off_with_password_and_code`        | Turning it off needs the password and a code.                                           |
| `test_new_recovery_codes`                        | New codes replace the old ones.                                                         |
| `test_the_status_page_offers_setup_when_off`     | The status page leads to setup.                                                         |
| `test_staff_must_set_it_up_before_anything_else` | Staff are sent to setup from every page, can use the app after, and cannot turn it off. |

### Household members, invitations and roles

File: `e2e/e2e_households.py`

| Test                                                                | What it checks                                                                                                                                     |
| ------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| `MembersTests.test_the_members_page_is_in_the_user_menu`            | Menu entry opens the members page.                                                                                                                 |
| `MembersTests.test_invite_a_new_person_who_joins_and_logs_an_entry` | Invite by email, the invitee creates an account from the link, adds a note as a caregiver, cannot manage.                                          |
| `MembersTests.test_an_existing_user_logs_in_to_accept`              | An existing user logs in, joins, and then has two households.                                                                                      |
| `MembersTests.test_the_wrong_account_is_told_so`                    | An invitation opened by another account is refused.                                                                                                |
| `MembersTests.test_withdraw_an_invitation`                          | A withdrawn link no longer works.                                                                                                                  |
| `MembersTests.test_send_an_invitation_again_replaces_the_link`      | Sending again invalidates the old link.                                                                                                            |
| `MembersTests.test_cannot_invite_someone_already_a_member`          | Inviting a member is refused.                                                                                                                      |
| `MembersTests.test_change_a_role_and_remove_a_member`               | Change a role, remove a member; the account stays.                                                                                                 |
| `MembersTests.test_the_last_owner_cannot_step_down_or_be_removed`   | A household always keeps an owner.                                                                                                                 |
| `MembersTests.test_a_member_can_leave_but_the_last_owner_cannot`    | "Leave this household" in the menu.                                                                                                                |
| `RolesTests.test_read_only_members_can_look_but_not_change`         | Read-only: pages open, add pages are 403, no delete buttons.                                                                                       |
| `RolesTests.test_caregivers_add_entries_but_do_not_manage`          | Caregiver: entries yes; children, members, settings and users no.                                                                                  |
| `RolesTests.test_owners_manage_everything_in_their_household`       | Owner: all household pages, not the platform's users.                                                                                              |
| `RolesTests.test_roles_follow_the_household_in_use`                 | Owner in one household and read-only in another get the right to write in each.                                                                    |
| `HouseholdSwitchTests.test_the_user_menu_switches_household`        | **Bug:** the menu button for another household fails ([known issue](known-issues.md#buttons-with-a-name-are-not-sent-when-the-form-is-submitted)). |
| `HouseholdSettingsTests.*` (2 tests)                                | The owner edits name and nap/feeding settings; they belong to one household only.                                                                  |

### Isolation between households

File: `e2e/e2e_households.py` (class `IsolationTests`)

| Test                                                  | What it checks                                                          |
| ----------------------------------------------------- | ----------------------------------------------------------------------- |
| `test_lists_only_show_my_household`                   | Children, notes and tags of another household are not listed.           |
| `test_the_other_households_pages_are_not_found`       | Their child, dashboard, note and tag pages are 404.                     |
| `test_forms_only_offer_my_children`                   | The child choice in a form has only my children.                        |
| `test_posting_for_the_other_child_is_refused`         | A forged POST for another household's child saves nothing.              |
| `test_the_other_households_uploaded_files_are_closed` | Uploaded files are served only to the household (and not to a visitor). |
| `test_the_api_only_shows_my_household`                | The API list has only my children; the other child's URL is 404.        |

### Account: settings, email, deletion

File: `e2e/e2e_account.py`

| Test                                                                            | What it checks                                                                                                                                                                                            |
| ------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `UserMenuTests.test_the_user_menu_leads_to_the_account_pages`                   | Every account link in the user menu opens its page.                                                                                                                                                       |
| `UserSettingsTests.test_change_name_and_dashboard_settings`                     | Name and dashboard settings are saved.                                                                                                                                                                    |
| `UserSettingsTests.test_the_language_can_be_changed`                            | The language setting is saved.                                                                                                                                                                            |
| `UserSettingsTests.test_regenerate_the_old_style_key`                           | **Bug:** regenerating the key gives 400 ([known issue](known-issues.md#buttons-with-a-name-are-not-sent-when-the-form-is-submitted)).                                                                     |
| `EmailChangeTests.test_change_the_email_through_a_link_sent_to_the_new_address` | Link to the new address, confirm, old address told, log in with the new.                                                                                                                                  |
| `EmailChangeTests.test_the_password_is_needed`                                  | The password is required.                                                                                                                                                                                 |
| `EmailChangeTests.test_an_address_in_use_is_refused`                            | Another account's address is refused.                                                                                                                                                                     |
| `EmailChangeTests.test_another_account_cannot_use_the_link`                     | The link only works for the account that asked.                                                                                                                                                           |
| `AccountDeletionTests.*` (5 tests)                                              | Deleting removes a household nobody else is in; password needed; the only owner of a shared household must hand over first; a caregiver leaving keeps the household; staff cannot delete themselves here. |

### API tokens

File: `e2e/e2e_account.py` (class `ApiTokenTests`)

| Test                                           | What it checks                                                                   |
| ---------------------------------------------- | -------------------------------------------------------------------------------- |
| `test_create_use_and_revoke_a_token`           | Create (shown once), use on the API, listed with last use, revoke, then refused. |
| `test_a_token_can_only_see_its_own_household`  | A token sees only its owner's household.                                         |
| `test_several_tokens_are_independent`          | Revoking one does not affect another.                                            |
| `test_the_default_key_is_listed_and_revocable` | The older single key is listed and can be revoked.                               |
| `test_wrong_tokens_are_rate_limited`           | Many wrong tokens get 429, then even a good token waits.                         |
| `test_a_user_cannot_use_another_users_token`   | Another user's token is not listed or revocable (404).                           |

### REST API

File: `e2e/e2e_api.py` (class `ApiTests`)

| Test                                                     | What it checks                                               |
| -------------------------------------------------------- | ------------------------------------------------------------ |
| `test_the_api_needs_a_token`                             | No token, no data.                                           |
| `test_children_create_read_update_delete`                | The full life of a child through the API.                    |
| `test_entries_over_the_api_show_up_in_the_pages`         | A note made by the API appears in the web page.              |
| `test_an_entry_for_another_households_child_is_refused`  | The API refuses another household's child.                   |
| `test_choose_the_household_with_a_header`                | `X-Household` chooses the household; read-only cannot write. |
| `test_read_only_and_caregiver_tokens_follow_their_roles` | Roles apply to tokens.                                       |
| `test_only_owners_see_caregivers_and_webhooks`           | The caregiver and webhook endpoints are for owners only.     |
| `test_the_profile_and_schema_endpoints`                  | `/api/profile` and `/api/schema`.                            |
| `test_the_browsable_api_opens_for_a_logged_in_user`      | The browsable API in the browser.                            |

### Children, tags and entries

File: `e2e/e2e_entries.py`

| Test                                                                    | What it checks                                                                                                 |
| ----------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| `ChildTests.test_add_a_child`                                           | Add a child; it belongs to the household; slug made.                                                           |
| `ChildTests.test_the_children_list_and_the_child_page`                  | The list and the link to a child.                                                                              |
| `ChildTests.test_search_the_children_list`                              | The list filter.                                                                                               |
| `ChildTests.test_edit_a_child`                                          | Edit a child.                                                                                                  |
| `ChildTests.test_delete_a_child_needs_the_name_and_removes_the_entries` | The name must be typed; the entries go with the child.                                                         |
| `ChildTests.test_two_households_can_have_a_child_with_the_same_name`    | Same name in two households.                                                                                   |
| `ChildTests.test_a_birth_date_in_the_future_is_refused`                 | **Bug:** a future birth date is accepted ([known issue](known-issues.md#a-child-can-be-born-in-the-future)).   |
| `TagTests.test_add_edit_and_delete_a_tag`                               | Tag life cycle and detail page.                                                                                |
| `TagTests.test_a_tag_name_is_unique_inside_the_household_only`          | Same tag name in two households, not twice in one.                                                             |
| `TagTests.test_tag_an_entry`                                            | Tagging a note creates the household's tag use.                                                                |
| `EntryTests.test_<kind>_add_list_edit_delete`                           | For each kind below: add through the form, see it in the list, edit it, delete it.                             |
| `EntryFormTests.test_an_entry_in_the_future_is_refused`                 | A future time is refused with a message.                                                                       |
| `EntryFormTests.test_a_note_in_the_future_is_refused`                   | **Bug:** a note can be dated in the future ([known issue](known-issues.md#a-note-can-be-dated-in-the-future)). |
| `EntryFormTests.test_a_feeding_that_ends_before_it_starts_is_refused`   | End before start is refused.                                                                                   |
| `EntryFormTests.test_overlapping_sleep_is_refused`                      | Overlapping periods are refused.                                                                               |
| `EntryFormTests.test_the_quick_add_menu_offers_every_entry_type`        | The quick-add menu links.                                                                                      |
| `EntryFormTests.test_filter_a_list_by_child`                            | A list filtered by child.                                                                                      |
| `EntryFormTests.test_the_timeline_shows_entries_of_every_kind`          | The timeline.                                                                                                  |

Kinds in `EntryTests`: `feeding`, `bottle_feeding`, `diaper_change`, `sleep`,
`tummy_time`, `temperature`, `weight`, `height`, `head_circumference`, `bmi`,
`medication`, `pumping`, `note` (13 tests, generated from one table in the file).

### Timers

File: `e2e/e2e_timers.py` (class `TimerTests`)

| Test                                             | What it checks                                                                         |
| ------------------------------------------------ | -------------------------------------------------------------------------------------- |
| `test_start_a_named_timer_for_a_child`           | Start a timer for a child; listed.                                                     |
| `test_the_quick_timer_button_starts_one`         | The quick-timer button in the menu.                                                    |
| `test_a_timer_counts_and_offers_entries_to_make` | The page counts up in the browser; "Sleep" opens the form filled from the timer; save. |
| `test_edit_restart_and_delete_a_timer`           | Edit, restart and delete.                                                              |
| `test_timers_of_another_household_are_not_found` | Another household's timer is 404 and not listed.                                       |

### Dashboards, reports and the welcome page

File: `e2e/e2e_dashboard_reports.py`

| Test                                                                       | What it checks                                                      |
| -------------------------------------------------------------------------- | ------------------------------------------------------------------- |
| `DashboardTests.test_the_child_dashboard_shows_the_cards`                  | The cards, with data.                                               |
| `DashboardTests.test_the_dashboard_of_all_children`                        | The all-children dashboard.                                         |
| `DashboardTests.test_a_child_without_entries_has_an_empty_dashboard`       | No data, no error.                                                  |
| `DashboardTests.test_the_welcome_page_greets_a_household_without_children` | No children leads to the welcome page.                              |
| `DashboardTests.test_the_dashboard_of_another_household_is_not_found`      | 404 for another household's child.                                  |
| `ReportTests.test_the_report_list_links_every_report`                      | The report list.                                                    |
| `ReportTests.test_every_report_opens_and_most_draw_a_chart`                | All 23 reports open; at least 12 draw a chart with the sample data. |
| `ReportTests.test_a_report_of_another_household_is_not_found`              | 404 for another household's child.                                  |
| `ReportTests.test_reports_open_for_a_child_without_data`                   | Reports without data do not break.                                  |

### Platform staff, admin, import and export

File: `e2e/e2e_staff.py`

| Test                                                                     | What it checks                                    |
| ------------------------------------------------------------------------ | ------------------------------------------------- |
| `StaffUserPagesTests.test_the_user_list`                                 | The user list.                                    |
| `StaffUserPagesTests.test_create_edit_and_delete_a_user`                 | Create, edit (caregiver group) and delete a user. |
| `StaffUserPagesTests.test_unlock_a_locked_user`                          | The unlock page opens.                            |
| `StaffUserPagesTests.test_the_admin_site_opens`                          | The admin and its main lists.                     |
| `StaffUserPagesTests.test_import_and_export_pages_open`                  | Import and export pages.                          |
| `StaffUserPagesTests.test_export_children_as_csv`                        | A CSV download contains the child.                |
| `StaffAccessTests.test_members_cannot_reach_the_user_pages_or_the_admin` | Ordinary users cannot reach staff pages.          |
| `StaffAccessTests.test_the_staff_menu_is_only_offered_to_staff`          | The "Users" and "Database Admin" menu entries.    |

## Not covered yet

- The e2e tests are **not run in CI**: that needs the browser installed in the
  workflow (`playwright install --with-deps chromium`) and about 6 minutes more.
- Language other than the default is only checked as a saved setting, not
  page by page.
- Webhook delivery to a real receiver, image upload to storage, and the Home
  Assistant and reverse-proxy modes are covered by unit tests only.
- Mobile layouts are only touched (quick add, quick timer at a narrow width).
