# Development environment

## Requirements

- Python 3.10+, pip, pipenv
  - On Windows, install Python first. The `python` command may only open the
    Microsoft Store.
- NVM, used to install NodeJS 24.x (LTS) and NPM 11.x
- Gulp
- Docker, with Docker Compose, running
- Possibly `libpq-dev`
  - This is necessary if `psycopg2` can't find an appropriate prebuilt binary.

<br>

## Installation

1. Install pipenv per [Pipenv installation](https://pipenv.pypa.io/en/latest/installation.html)

   For example:

   ```shell
   python -m pip install --user pipenv
   ```

   On Windows, this may install `pipenv` in a folder that is not on `PATH`. If
   the `pipenv` command is not found, add
   `%APPDATA%\Python\Python3XX\Scripts` (matching your Python version) to your
   `PATH` and open a new terminal.

2. Install required Python packages, including dev packages

   ```shell
   pipenv install --dev
   ```

   If this fails, install `libpq-dev` (e.g. `sudo apt install libpq-dev`) and try again.

   The dev packages include [Playwright](https://playwright.dev/python/), which
   the [end-to-end tests](#end-to-end-tests) use. Download its browser once:

   ```shell
   pipenv run playwright install chromium
   ```

3. Install NVM, then use it to install Node 24.x. To install NVM:

   - **Linux and macOS:** follow the
     [nvm instructions](https://github.com/nvm-sh/nvm#installing-and-updating).
   - **Windows:** uninstall any existing Node.js, then install
     [NVM for Windows](https://github.com/coreybutler/nvm-windows):

     ```powershell
     winget install --id CoreyButler.NVMforWindows -e
     ```

   Open a new terminal, then run:

   ```shell
   nvm install 24
   ```

4. Activate Node 24.x

   ```shell
   nvm use 24
   ```

5. Install Gulp CLI

   ```shell
   npm install -g gulp-cli
   ```

6. Install required Node packages

   ```shell
   npm install
   ```

7. Set, at least, the `DJANGO_SETTINGS_MODULE` environment variable

   ```shell
   # Linux and macOS
   export DJANGO_SETTINGS_MODULE=nesture.settings.development
   ```

   ```powershell
   # Windows PowerShell
   $env:DJANGO_SETTINGS_MODULE = "nesture.settings.development"
   ```

   These commands set the variable for the current terminal only. See
   [Configuration](../configuration/intro.md) for other settings and methods for
   defining them.

<br>

## How to run Nesture

1. Start the database

   ```shell
   docker compose up -d --wait
   ```

   This starts Postgres in Docker and waits until it is ready. Your data is kept
   in a Docker volume. `docker compose down` stops it and keeps the data, while
   `docker compose down -v` deletes the data. To use other settings, copy
   `.env.example` to `.env`. See [Database](../configuration/database.md).

2. Migrate the database

   ```shell
   gulp migrate
   ```

3. Build assets and run the server

   ```shell
   gulp
   ```

   This command will also watch for file system changes to rebuild assets and
   restart the server as needed.

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) and log in with the default
username and password (`admin`/`admin`).

<br>

## How to test Nesture

Complete the steps in [Installation](#installation) first, and start the database
with `docker compose up -d --wait`.

1. Run all tests

   ```shell
   gulp test
   ```

   The last line summarizes the results, for example
   `581/581 tests pass, and 0/581 tests fail.`

2. To run only some tests, name an app, module, class or method

   ```shell
   pipenv run python manage.py test core.tests.tests_models --settings=nesture.settings.test
   ```

3. Check formatting and code style

   ```shell
   gulp lint
   ```

   If this reports formatting problems, `gulp format` can fix most of them.

4. Optionally, run the tests with coverage, then view the report

   ```shell
   gulp coverage
   pipenv run coverage report
   ```

   `gulp coverage` runs the tests and records which lines of code they execute.
   The report from the second command ends with a `TOTAL` percentage. This is the
   share of code lines that ran during the tests, not the share of tests that
   passed.

<a id="end-to-end-tests"></a>

5. Run the end-to-end tests

   These open a real browser (Chromium) against a live server and click through
   the app: sign-up, invitations, two-factor login, every kind of entry, timers,
   reports, the API and the staff pages. They are slower than the unit tests
   (about 6 minutes) and are **not** part of `gulp test`.

   ```shell
   pipenv run python manage.py test e2e --pattern "e2e_*.py" --settings=nesture.settings.test --noinput --parallel 1
   ```

   Add `E2E_HEADED=1` to watch the browser. To run one file, class or test, and
   for everything the tests cover, how they work and how to add one, see the
   [end-to-end test plan](end-to-end-test-plan.md).

<br>

## Debugging

To debug in VSCode:

1. Copy `.vscode/launch.template.json` to `.vscode/launch.json`
2. Click Run -> Start Debugging (F5) and set your breakpoints in the python as desired
