# Architecture

This is a high level view of Nesture: its main components, what each one does,
and how information moves between them.

Nesture is a single [Django](https://www.djangoproject.com/) application. It
renders its web pages on the server, exposes a REST API, and stores everything in
one relational database. The only optional second process is the webhook delivery
worker.

## Diagram

Solid arrows are the main flows. Dotted arrows are optional and depend on
configuration.

```mermaid
flowchart TB
    subgraph clients["Clients"]
        browser["User's browser<br/>HTML pages and JavaScript"]
        apps["API clients<br/>mobile apps, MCP server,<br/>Home Assistant, keypads"]
    end

    proxy["Reverse proxy or ingress<br/>(optional)"]

    subgraph django["Nesture (Django application)"]
        static["Static file serving<br/>WhiteNoise"]
        middleware["Request pipeline<br/>sessions, CSRF, login, lockout,<br/>language, time zone, access expiry"]
        web["Web UI<br/>core, dashboard, reports,<br/>accounts"]
        api["REST API<br/>/api/"]
        admin["Admin and import/export<br/>/admin/"]
        domain["Domain models<br/>validation, permissions, signals"]
        queue["Webhook event recorder"]
    end

    worker["Webhook delivery worker<br/>manage.py deliver_webhooks"]
    db[("Database<br/>PostgreSQL")]
    media[("Media storage<br/>local disk or S3")]
    smtp["SMTP server"]
    receiver["Webhook receivers"]

    browser -- "page requests, form posts,<br/>session and CSRF cookies" --> proxy
    apps -- "JSON requests with API token" --> proxy
    proxy --> middleware
    proxy -- "requests for CSS, JS, fonts, icons" --> static
    static -- "static assets" --> browser

    middleware --> web
    middleware --> api
    middleware --> admin

    web -- "HTML, chart data, QR code" --> browser
    api -- "JSON" --> apps
    api -- "timer status JSON" --> browser
    admin -- "HTML, exported files" --> browser

    web <--> domain
    api <--> domain
    admin <--> domain
    domain <-- "records, users, settings,<br/>sessions, cache" --> db
    domain -- "record saved or deleted" --> queue
    queue -- "pending events" --> db

    web -- "uploaded photos" --> media
    api -- "uploaded photos" --> media
    media -. "photos and thumbnails<br/>(via web server or S3)" .-> browser

    db -- "due events" --> worker
    worker -. "signed POST: event type and record ID" .-> receiver
    receiver -. "reads record details<br/>with its own token" .-> proxy
    web -. "password reset email" .-> smtp
```

If there is no reverse proxy, clients connect to the application server
(Gunicorn or uWSGI) directly.

## Main information flows

1. **Using the web pages.** The browser requests a page or posts a form. The
   request passes through the middleware, a view reads or writes the database
   through the models, and the server returns HTML.
2. **Logging through the API.** A client sends JSON with an API token. A
   serializer validates it, the model is saved, and JSON comes back.
3. **Timers.** A running timer is a row in the database. The browser counts the
   seconds itself and asks `GET /api/timers/<id>/` every 30 seconds, using its
   session cookie, to pick up changes made elsewhere. When a timer is turned into
   an entry (a feeding, for example), the entry is saved and the timer is deleted
   in one transaction.
4. **Dashboard.** Cards are rendered on the server. If the user has set a refresh
   rate, the browser reloads the whole page on that interval.
5. **Reports.** The server builds each chart with Plotly and embeds it in the
   page. The browser draws it with Plotly.js.
6. **Webhooks:** They let other applications react to changes, such as a
   logged feeding, without repeatedly asking the API. The feature is optional. It
   has three parts:

   - The **event recorder** only writes to the database, so saving a record does
     not wait on an external system. Saving or deleting a watched record queues one event per active
     endpoint.
   - The **delivery worker** sends events separately from the web application, so
     a slow or offline receiver can be retried without affecting it.
   - The **receivers** are your own applications, which decide what to do with
     each event.

   Requests are signed, so a receiver that checks the signature can reject forged
   ones. They carry no record contents, so a receiver must read details through
   the API, where normal permissions apply.

## Components

### User's browser

- **Does:** Displays the server-rendered, Bootstrap-based pages. JavaScript runs
  the timer display, dashboard refresh, pull to refresh, tag editor, form submit
  spinner and charts. It remembers whether advanced form fields are open in
  `localStorage`.
- **Inputs:** HTML, static assets, photos, timer JSON.
- **Outputs:** Page requests, form posts with a CSRF token, session cookie,
  uploaded photos.
- **Code:** `*/templates/`, `*/static_src/`

### API clients

- **Does:** Programs that log or read data without the web pages, such as mobile
  apps, the [MCP server](../mcp.md), Home Assistant integrations and hardware
  keypads. They live outside this repository. A device can be paired by scanning
  the [login QR code](../login-qr-code.md).
- **Inputs:** JSON responses; the instance URL and API token.
- **Outputs:** Authenticated JSON requests.

### Reverse proxy or ingress (optional)

- **Does:** Terminates HTTPS, forwards requests, and can serve uploaded media.
  It can also authenticate users and pass their name in a header
  (`REVERSE_PROXY_AUTH`), or act as Home Assistant ingress.
- **Why a Reverse proxy:**
  - **HTTPS:** It holds the certificate and encrypts passwords, session cookies
    and API tokens in transit.
  - **Uploaded media:** With `DEBUG` off, Django does not serve local media, so
    a web server such as this one must. CSS and JavaScript do not depend on it.
  - **External login:** An authentication proxy can sign users in. With
    `REVERSE_PROXY_AUTH`, clients must not be able to reach the application
    server directly, or they could forge the user header.
  - **Home Assistant:** Ingress opens Nesture inside its interface.
  - **Operations:** Depending on its configuration, it can share one address
    between applications, buffer slow clients and limit request size or rate.

  It is not needed for local development or a quick trial on your own machine.

- **Inputs:** Requests from clients.
- **Outputs:** Forwarded requests with proxy headers; responses to clients.
- **Code:** Not part of the application. See [Proxy configuration](../setup/proxy.md)
  and `etc/nginx.conf` for an example.

### Static file serving

- **Does:** WhiteNoise serves compiled CSS, JavaScript, fonts and icons. Gulp
  builds them from `static_src/` before deployment, and Django's `collectstatic`
  gathers them into `static/`.
- **Inputs:** Requests under `static/` and for root icon files.
- **Outputs:** Compressed, cacheable files.
- **Code:** `gulpfile.js`, `gulpfile.config.js`, `static/`

### Request pipeline (middleware)

- **Does:** Runs on requests to the application. It handles sessions, login,
  CSRF, CORS, lockout after repeated failed logins (django-axes), each user's
  language and time zone, access expiry, the active household, and Home
  Assistant paths.
- **Inputs:** HTTP requests, cookies and headers.
- **Outputs:** A request with a user, language and time zone attached, or a
  rejection.
- **Code:** `nesture/middleware.py`, `nesture/settings/base.py`

### Web UI

- **Does:** Serves the pages, split across four Django apps:

  | App         | Responsibility                                                              |
  | ----------- | --------------------------------------------------------------------------- |
  | `core`      | Lists and forms for children, entries, measurements, tags, timers; timeline |
  | `dashboard` | Per-child summary cards                                                     |
  | `reports`   | Charts of trends and patterns, including growth percentiles                 |
  | `nesture`   | Login, password reset, users, households, per-user settings, QR code        |

- **Inputs:** Authenticated requests and form data.
- **Outputs:** HTML pages, redirects, saved records.

### REST API

- **Does:** Django REST framework endpoints under `/api/` for children, entries,
  measurements, timers, tags, caregivers, webhook endpoints, app data, the
  current profile and the OpenAPI schema. It supports filtering, ordering and
  pagination, and checks Django model permissions.
- **Inputs:** JSON or form data, with a token or a logged in session.
- **Outputs:** JSON and HTTP status codes.
- **Code:** `api/`. See the [API documentation](../api.md).

### Admin and import/export

- **Does:** Django's admin area, with django-import-export for bulk import and
  export of records.
- **Inputs:** Staff actions and imported files.
- **Outputs:** Changed records and exported files.
- **Code:** `core/admin.py`, `webhooks/admin.py`. See
  [Import and export](../import-export.md).

### Domain models

- **Does:** The shared core used by the web UI, API and admin. It defines
  `Child`, the activity and measurement records, `Timer`, `Tag` and `AppData`,
  and holds the rules, such as no future times and no overlapping sleep or
  feeding periods. It calculates durations and the nap flag on save.
- **Inputs:** Data from forms, serializers and imports.
- **Outputs:** Validation errors, database rows, save and delete signals.
- **Code:** `core/models.py`, `nesture/models.py`

### Households and tenant isolation

- **Does:** Keeps one family's data from ever reaching another. A `Household`
  is the tenant. A user reaches it through a `Membership` that carries a role
  (owner, caregiver or read-only), and can belong to several households. Every
  child, tag, timer and webhook endpoint has a household, and every entry has
  one through its child. The household also holds the settings that used to be
  site-wide (nap hours, how time between feedings is measured).
- **How it is enforced:** Tenant models have a manager with
  `for_household()`, and `for_household(None)` returns nothing. The filter is
  applied in a few shared places and not view by view:
  - `nesture.mixins.PermissionRequiredMixin` limits the queryset of every page
    of tenant data, including the reports and child dashboards, and checks the
    role, so a read-only member cannot write;
  - `api.permissions.NestureDjangoModelPermissions` picks the household of an
    API request, and `api.views.HouseholdViewSetMixin` limits the queryset;
  - `nesture.tenancy.scope_form_fields()` limits every choice field of a form
    or filter, and the API's `HouseholdPrimaryKeyRelatedField` does the same
    for ids in a request, so an id from another household is "not a valid
    choice" and never attaches data across households;
  - tags are looked up and created inside the household of the entry, and
    webhook events go only to the endpoints of the household that changed;
  - uploaded files are served by `nesture.views.ProtectedMedia`, which checks
    the household.
- **Active household:** `nesture.middleware.ActiveHousehold` takes it from the
  session, set by the household switcher, and otherwise uses the user's first
  household. API clients send `X-Household: <id>`. A household the user does
  not belong to is refused, never replaced by a default. A user with no
  household gets `403` on every page and endpoint of tenant data.
- **Not filtered on purpose:** the default `objects` manager stays unrestricted,
  because migrations, management commands and the Django admin area need the
  whole table. The admin area, `/users/` and the user management pages are for
  platform staff (`is_staff`) only; household members never get that flag.
- **Tests:** `nesture/tests/tests_tenant_isolation.py` builds two households
  and tries every page and endpoint across them. `test_every_route_is_covered`
  fails when a route is added that is neither tested there nor listed as
  exempt, with a reason.
- **Code:** `nesture/tenancy.py`, `nesture/mixins.py`, `nesture/middleware.py`,
  `api/permissions.py`

### Accounts

`nesture/account_views.py` and `account_forms.py` hold sign-up, login,
members, email change, deletion, tokens and two-factor.

- **Sign-up** creates no row until the emailed link is opened (a signed token,
  `django.core.signing`, 3 days); the password is chosen there. Emails are
  unique, case-insensitively, by a Postgres index on `lower(email)`.
- **Roles to permissions**: `nesture/permissions.py` has an auth backend that
  answers `has_perm` from the _active_ membership (`ActiveHousehold` and the API
  permission class set it for the request). Users with groups or individual
  permissions keep exactly those.
- **Invitations** store a hash of the token; a partial unique constraint keeps
  one open invitation per address and household.
- **Two-factor**: `nesture/totp.py` (RFC 6238, standard library only). A correct
  password with a confirmed device puts `pre_2fa` in the session and the user
  logs in at `/login/verify/`; `/admin/login/` redirects to the normal login.
  `StaffTwoFactor` middleware enforces it for staff.
- **Rate limits** (`nesture/ratelimit.py`) count in the Django cache by client
  address (`nesture/net.py`, `CLIENT_IP_HEADER`/`TRUSTED_PROXY_COUNT`) and by
  email or user. The cache is the database now; step 8 moves it to Redis.
- `nesture/checks.py` refuses `HOSTED_PRODUCT` with reverse proxy auth, Home
  Assistant support, the default admin, or without staff two-factor.

### Webhook event recorder

- **Does:** Listens for save and delete signals and queues an event for each
  active endpoint. A failure here does not stop the record from being saved.
  `QuerySet.update()` sends no signal, so it queues nothing.
- **Inputs:** Model signals.
- **Outputs:** Rows in the event queue table.
- **Code:** `webhooks/signals.py`, `webhooks/models.py`

### Webhook delivery worker

- **Does:** Sends queued events, signed with HMAC-SHA256. It makes up to five
  attempts with a growing delay. It does not run on its own: schedule it, or
  keep it running with `--every`. See [Webhooks](../configuration/webhooks.md).
- **Inputs:** Due events and endpoint URLs and secrets from the database.
- **Outputs:** HTTP POST requests naming the event type and record ID, with no
  record contents; delivery status in the database.
- **Code:** `webhooks/delivery.py`,
  `webhooks/management/commands/deliver_webhooks.py`

### Database

- **Does:** Stores records, users, permissions, API tokens, user and site
  settings, sessions, the cache, the webhook queue and growth percentile tables.
  It is PostgreSQL: in Docker for development, on Neon in production.
- **Inputs:** Queries from the application and the worker.
- **Outputs:** Stored data.
- **Configuration:** [Database](../configuration/database.md)

### Media storage

- **Does:** Holds uploaded child photos and note images, on local disk or in
  S3-compatible storage. Thumbnails are generated with django-imagekit. Django
  serves local media itself only when `DEBUG` is on; otherwise the web server or
  storage service must serve it.
- **Inputs:** Uploaded images.
- **Outputs:** Image files and thumbnails.
- **Configuration:** [Storage](../configuration/storage.md)

### SMTP server (optional)

- **Does:** Delivers password reset email. Without `EMAIL_HOST`, messages are
  printed to the console.
- **Inputs:** Email from the application.
- **Outputs:** Email to the user.
- **Configuration:** [Email](../configuration/email.md)

### Webhook receivers (optional)

- **Does:** External applications that react to changes.
- **Inputs:** Signed event notifications.
- **Outputs:** An HTTP success status, and any API requests for details.
