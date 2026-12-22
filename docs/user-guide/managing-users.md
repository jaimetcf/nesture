# Managing Users

## Creating a User

<video style="max-width: 320px;" autoplay controls loop muted playsinline>
  <source src="../../assets/videos/user_add.mp4" type="video/mp4">
</video>

## Changing User Settings

<video style="max-width: 320px;" autoplay controls loop muted playsinline>
  <source src="../../assets/videos/user_settings.mp4" type="video/mp4">
</video>

## Changing User Password

<video style="max-width: 320px;" autoplay controls loop muted playsinline>
  <source src="../../assets/videos/user_password.mp4" type="video/mp4">
</video>

## Caregiver Users

A caregiver is a user intended for a babysitter or other temporary carer. The
role is a Django group, so it grants a set of model permissions and nothing
more.

With the default group permissions, a caregiver can:

- view children, timers, feedings, diaper changes, sleep entries, medication,
  temperature, weight, notes and tummy time;
- add and edit feedings, diaper changes, sleep entries, timers, medication,
  temperature, weight, notes and tummy time, through both the web interface and
  the API;
- open the child dashboard, the timeline and the reports for those entry types;
- read the [app data](../api.md#app-data) that applications keep through the
  API, without changing it.

With those defaults, a caregiver cannot:

- delete any entry, including a timer;
- see or record pumping, height, BMI or head circumference, in lists, on the
  dashboard, in the timeline or in reports;
- manage children, tags, users, change the household settings or reach the
  database admin area.

The group is a starting point, not a fixed role. A caregiver is an ordinary
Django user, so the permissions can be extended per user afterwards — grant the
ones the group does not include, such as pumping or the growth measurements —
from the database admin area at `/admin/`, where Django's built-in permission
picker lives. The granularity is **additive only**: Django has no per-user deny,
so an individual can be given more than the group, not less. Take a permission
away from one caregiver and it either stays granted through the group or has to
be removed for everybody.

Group permission changes apply to all existing members, not just newly created
users. Each migration run adds any missing default permissions back to the
group and retains manually added permissions. Removing a default from the group
is therefore not a lasting restriction: the next `migrate` restores it.
Per-user permissions are the way to extend one caregiver's access without
changing everybody else's defaults.

Converting a timer into a feeding, sleep or tummy-time entry deletes the timer.
A caregiver can do this for the timers they started. Converting another user's
timer requires `core.delete_timer`, which also permits deleting any timer.
Editing a timer does not change who it belongs to, and changing the user of an
existing timer through the API also requires `core.delete_timer`.

Tags already attached to an entry remain visible and are preserved when a
caregiver edits the entry without changing its tags. Changing tag assignments
requires `core.change_tag`; creating new tag names additionally requires
`core.add_tag`. These permissions are not included in the caregiver group.

!!! warning "The role is not limited to one child"

    A caregiver has access to every child on the instance, and may edit entries
    that other users created. There is no per-child grant, and Nesture does
    not record which user created an entry, so a caregiver's entries cannot be
    told apart from anyone else's afterwards.

To withdraw access, clear the **Active** checkbox on the user, or delete the
user. Subsequent web and API requests are denied, including requests using an
existing API key. Do not simply clear the **Caregiver** checkbox in Nesture's
user form: saving with neither restricted role selected makes the account a
standard (superuser) user. Removing group membership directly in Django's admin
does not itself change the superuser flag, but any other permissions remain.

Read only and caregiver are mutually exclusive: a caregiver creates entries,
which is exactly what the read-only role forbids. Caregiver and **Staff** are
also mutually exclusive in the user form and the `createuser` command, because
staff access opens administrative pages. When converting an existing account,
review its other groups and individual permissions as well. Changing a role
does not remove those additional grants, so switching an extended caregiver to
read only does not necessarily remove all write access.

## Access Expiry

A user can be given an **Access expires** time in the user form, for example
for a babysitter who helps out for a weekend. From that time on, the user is
signed out, cannot sign in and cannot use the API, including with an existing
API key. The account itself is left unchanged: clearing or moving the time
restores access. Users cannot change their own expiry time.

## Caregivers from Another Application

An application can create a caregiver without the admin area, through the
[API](../api.md) at `/api/caregivers/`. It needs the same permissions as adding
a user in the admin area, so caregivers and read-only users cannot create
caregivers of their own.

```bash
curl -X POST https://baby.example.com/api/caregivers/ \
  -H "Authorization: Token <api key>" \
  -H "Content-Type: application/json" \
  -d '{"username": "grandma", "email": "grandma@example.com", "first_name": "Grandma", "access_expires": "2026-10-04T18:00:00+02:00"}'
```

The account is a caregiver with the group defaults described above. It is meant
to be used through its API key, which is returned in the response to that
request and not again.

An `email` address is optional, whether it is given when the account is created
or later. Without one the account has no usable password and the API key is the
only way in. With one it has a password nobody knows, so its owner can use the
forgot-password flow to set a password of their own and sign in to Nesture
directly. `access_expires` is optional and is the same
[Access Expiry](#access-expiry) as in the user form.

The route reaches caregiver accounts and nothing else. An account in any other
role, or with staff or superuser status, cannot be read or changed through it,
and the role of an account made here cannot be raised through it either —
there is no staff, superuser or groups field to send. There is no delete: to
withdraw access, `PATCH` the account with `"is_active": false`, or set an
`access_expires` in the past.

## Creating a User from the Command Line

A user's type can be:

- Caregiver (can view the child dashboard and add/edit feedings, diaper
  changes, sleep entries, timers, medication, temperature, weight, notes and
  tummy time for every child on the instance. Intended for a babysitter or
  other temporary carer; the default timer and tag restrictions above apply)
- Read only (can access all data but not make new entries)
- Standard (default, can access and make/edit any type of entry)
- Staff (can access user management and the Database Admin area;
  available actions still depend on the account's permissions)

There are 2 ways you can create a user from the command line:

1. Passing user's password as an argument:

```shell
python manage.py createuser --username <username> --password <password>
```

This will create a user with the standard privileges.

2. Interactively setting user's password:

```shell
python manage.py createuser --username <username>
```

You will then be prompted to enter and confirm a password.

- If you want to create a user with read only privileges, pass in the `--read-only` flag:

```shell
python manage.py createuser --username <username> --password <password> --read-only
```

- To create a caregiver who can log feedings, diaper changes, sleep, timers,
  medication, temperature, weight, notes and tummy time, pass `--caregiver`.
  It cannot be combined with `--read-only` or `--is-staff`:

```shell
python manage.py createuser --username <username> --password <password> --caregiver
```

- If you want to create a user with the highest level of permission, you can append the `--is-staff` argument:

```shell
python manage.py createuser --username <username> --is-staff
```

- Another argument you can use with this command is `--email`

```shell
python manage.py createuser --username <username> --email <email>
```

- To get a list of supported commands:

```shell
python manage.py createuser --help
```

## Households

Everything Nesture records belongs to a **household**, and people only ever see
the data of a household they are a member of. Two families on the same
installation never see each other's children, entries, tags, timers, webhooks or
photos.

A user's **role** in a household is one of:

- **Owner**: everything the account's permissions allow, and the household's
  settings (name, nap hours, how the time between feedings is measured) under
  the user menu;
- **Caregiver**: logs entries, within the account's permissions;
- **Read-only**: can look at the household's data but not change it.

A person can belong to several households, with a different role in each. The
user menu then lists them, and choosing one switches every page to it. API
clients choose with the `X-Household` header (see the [API](../api.md)).

Households and memberships are created in the database admin area for now, and
from the command line with `createuser --household "Name"`. Without
`--household`, a new user joins the only household there is, or gets one of
their own when there are several. Settings that used to be site-wide, such as
the nap hours, are now set per household.

## Accounts and Households

### Signing up

With `SIGNUP_ENABLED`, the login page links to a sign-up form (name, email,
household name). A link is emailed; opening it asks for a password and creates
the account, a household, and makes the new user its owner. If the address
already has an account, the email says so instead of a link, and the page looks
the same, so the form does not reveal who has an account.

Users log in with their email address (or username) and password.

### Members and invitations

Owners open **Household members** in the user menu. They can invite someone by
email with a role (owner, caregiver or read-only), withdraw or resend an
invitation (a new link replaces the old one), change a member's role, and remove
a member. Invitations last 7 days. Whoever opens the link has proved they own
the address: someone without an account chooses a name and password and joins;
someone with an account logs in and joins, and then belongs to both
households. A household always keeps at least one owner. Any member can leave a
household, except its last owner.

What a member may do comes from their role in the household they are using,
so someone who is an owner in one household and read-only in another has
exactly those rights in each. (Accounts that an administrator gave groups or
individual permissions keep exactly those, as before.)

### Email, password and deleting the account

Users change their email from the user menu: the new address gets a link,
and the old address is told afterwards. Password changes and password reset
work as before. **Delete account** asks for the password, deletes households
where the user is the only member, and is refused for the only owner of a
household that has other members (make one of them an owner first).

### Two-factor login

Any user can add an authenticator app (TOTP) under **Two-factor login**. Setup
shows a QR code, checks a code, and shows eight single-use recovery codes once.
Turning it off or getting new codes needs the password and a code. With
`REQUIRE_2FA_FOR_STAFF`, staff must set it up and cannot turn it off.

### Limits

Sign-up, sign-up links, password reset, invitations, email changes, second-factor
codes, account deletion and wrong API tokens are rate limited; the limits are in
`RATE_LIMITS` in the settings. Too many attempts get a 429 response.
