import all from "gulp-all";
import child_process from "child_process";
import concat from "gulp-concat";
import config from "./gulpfile.config.js";
import * as dartSass from "sass";
import { deleteAsync } from "del";
import flatten from "gulp-flatten";
import fs from "fs";
import fontello from "gulp-fontello";
import gStylelintEsm from "gulp-stylelint-esm";
import gulp from "gulp";
import gulpSass from "gulp-sass";
import minify from "gulp-minify";
import os from "os";
import path from "path";
import sassGlob from "gulp-sass-glob";

const es = child_process.execSync;
const sass = gulpSass(dartSass);
const spawn = child_process.spawn;
// Run through Node: Windows cannot spawn the "npx" shell script directly.
const PRETTIER = "node_modules/prettier/bin/prettier.cjs";

/**
 * Spawns a command for pipenv.
 *
 * @param command
 *   Command and arguments.
 *
 * @returns {Promise<unknown>}
 *
 * @private
 */
function _runInPipenv(command) {
  command.unshift("run");
  command = command.concat(process.argv.splice(3));
  return new Promise((resolve, reject) => {
    spawn("pipenv", command, { stdio: "inherit" }).on("exit", function (code) {
      if (code) {
        reject();
      }
      resolve();
    });
  });
}

/**
 * Run Command
 *
 * @param command
 *   Command and arguments.
 *
 * @returns {Promise<unknown>}
 *
 * @private
 */
function _runCommand(program, command) {
  return new Promise((resolve, reject) => {
    spawn(program, command, { stdio: "inherit" }).on("exit", function (code) {
      if (code) {
        reject();
      }
      resolve();
    });
  });
}

/**
 * Runs the tests _not_ tagged "isolate", then each isolated test, and prints
 * one summary for all of them.
 *
 * @param runner
 *   Command that runs `manage.py`.
 * @param args
 *   Extra arguments for the main test run.
 *
 * @returns {boolean}
 *   Whether every run succeeded.
 *
 * @private
 */
function _runTests(runner, args) {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "nesture-tests-"));
  const runs = [["--parallel", "--exclude-tag", "isolate", ...args]].concat(
    config.testsConfig.isolated.map((name) => [name]),
  );
  const totals = { total: 0, failed: 0, skipped: 0 };
  let succeeded = true;
  let incomplete = 0;

  runs.forEach((run, index) => {
    const file = path.join(directory, `${index}.json`);
    const { status } = child_process.spawnSync(
      "pipenv",
      [
        "run",
        ...runner,
        "manage.py",
        "test",
        "--settings=nesture.settings.test",
        ...run,
      ],
      { stdio: "inherit", env: { ...process.env, TEST_SUMMARY_FILE: file } },
    );
    succeeded = succeeded && status === 0;
    if (fs.existsSync(file)) {
      const counts = JSON.parse(fs.readFileSync(file, "utf8"));
      Object.keys(totals).forEach((key) => (totals[key] += counts[key]));
    } else {
      incomplete++;
    }
  });
  fs.rmSync(directory, { recursive: true, force: true });

  const { total, failed, skipped } = totals;
  let summary = `${total - failed - skipped}/${total} tests pass, and ${failed}/${total} tests fail.`;
  if (skipped) {
    summary += ` ${skipped} skipped.`;
  }
  if (incomplete) {
    summary += ` ${incomplete} test run(s) did not complete and are not counted.`;
  }
  console.log(`\n${summary}`);
  return succeeded && !incomplete;
}

/**
 * Deletes local static files.
 *
 * @returns {*}
 */
function clean() {
  return deleteAsync(["**/static", "static"]);
}

/**
 * Runs coverage operations.
 *
 * @param cb
 */
function coverage(cb) {
  // Erase any previous coverage results.
  es("pipenv run coverage erase", { stdio: "inherit" });

  // Run tests with coverage.
  const passed = _runTests(["coverage", "run"], []);

  // Combine coverage results.
  es("pipenv run coverage combine", { stdio: "inherit" });

  cb();
  process.exit(passed ? 0 : 1);
}

/**
 * Builds the documentation site locally.
 */
function docsBuild() {
  return _runInPipenv(["mkdocs", "build"]);
}

/**
 * Deploys the documentation site to GitHub Pages.
 */
function docsDeploy() {
  return _runInPipenv(["mkdocs", "gh-deploy"]);
}

/**
 * Serves the documentation site, watching for changes.
 */
function docsWatch() {
  return _runInPipenv(["mkdocs", "serve"]);
}

/**
 * Builds and copies "extra" static files to configured paths.
 */
function extras() {
  return all(
    gulp
      .src(config.extrasConfig.fonts.files, { encoding: false })
      .pipe(gulp.dest(config.extrasConfig.fonts.dest)),
    gulp
      .src(config.extrasConfig.images.files, { encoding: false })
      .pipe(flatten({ subPath: 3 }))
      .pipe(gulp.dest(config.extrasConfig.images.dest)),
    gulp
      .src(config.extrasConfig.logo.files, { encoding: false })
      .pipe(flatten({ subPath: 3 }))
      .pipe(gulp.dest(config.extrasConfig.logo.dest)),
    gulp
      .src(config.extrasConfig.root.files, { encoding: false })
      .pipe(gulp.dest(config.extrasConfig.root.dest)),
  );
}

/**
 * Runs Black formatting on Python code.
 */
function format() {
  return all(
    _runInPipenv(["black", "."]),
    _runInPipenv(["djlint", "--reformat", "."]),
    _runCommand(process.execPath, [PRETTIER, ".", "--write"]),
  );
}

/**
 * Runs linting on Python and SASS code.
 */
function lint() {
  return all(
    _runInPipenv(["black", ".", "--check", "--diff", "--color"]),
    _runInPipenv(["djlint", "--check", "."]),
    _runCommand(process.execPath, [PRETTIER, ".", "--check"]),
    gulp.src(config.watchConfig.stylesGlob).pipe(
      gStylelintEsm({
        reporters: [{ formatter: "string", console: true }],
      }),
    ),
  );
}

/**
 * Builds and copies JavaScript static files to configured paths.
 */
function scripts() {
  const streams = [];
  const types = ["vendor", "graph", "app", "tags_editor"];
  types.forEach((type) => {
    streams.push(
      gulp
        .src(config.scriptsConfig[type])
        .pipe(concat(`${type}.js`))
        .pipe(
          minify({
            ext: { min: ".js" },
            noSource: true,
          }),
        )
        .pipe(gulp.dest(config.scriptsConfig.dest)),
    );
  });
  return all(streams);
}

/**
 * Builds and copies CSS static files to configured paths.
 */
function styles() {
  // Silence Dart Sass deprecations until bootstrap is updated to support the changes.
  // @see https://github.com/twbs/bootstrap/issues/40962
  const silenceDeprecations = [
    "color-functions",
    "global-builtin",
    "import",
    "mixed-decls",
  ];
  return gulp
    .src(config.stylesConfig.app)
    .pipe(sassGlob({ ignorePaths: config.stylesConfig.ignore }))
    .pipe(sass.sync({ silenceDeprecations }).on("error", sass.logError))
    .pipe(concat("app.css"))
    .pipe(gulp.dest(config.stylesConfig.dest));
}

/**
 * Runs all tests, then prints a summary of the results.
 *
 * @param cb
 */
function test(cb) {
  const passed = _runTests(["python", "-Wa"], process.argv.splice(3));
  cb();
  process.exit(passed ? 0 : 1);
}

/**
 * Updates glyphs font data from Fontello.
 */
function updateGlyphs() {
  return gulp
    .src(config.glyphFontConfig.configFile, { encoding: false })
    .pipe(fontello({ assetsOnly: false }))
    .pipe(gulp.dest(config.glyphFontConfig.dest));
}

/**
 * Watches for changes in configured files.
 */
function watch() {
  gulp.watch(config.watchConfig.scriptsGlob, scripts);
  gulp.watch(config.watchConfig.stylesGlob, styles);
}

/**
 * Django management command passthroughs.
 */

gulp.task("collectstatic", function (cb) {
  let command = ["run", "python", "manage.py", "collectstatic"];

  /* Use base settings if no settings parameter is supplied. */
  const parameters = process.argv.splice(3);
  let noSettings = true;
  for (let i = 0; i < parameters.length; i++) {
    if (parameters[i].substring(0, 10) === "--settings") {
      noSettings = false;
      break;
    }
  }
  if (noSettings) {
    parameters.push("--settings=nesture.settings.base");
  }

  command = command.concat(parameters);
  spawn("pipenv", command, { stdio: "inherit" }).on("exit", cb);
});

gulp.task("compilemessages", () => {
  return _runInPipenv(["python", "manage.py", "compilemessages"]);
});

gulp.task("fake", () => {
  return _runInPipenv(["python", "manage.py", "fake"]);
});

gulp.task("migrate", () => {
  return _runInPipenv(["python", "manage.py", "migrate"]);
});

gulp.task("makemessages", () => {
  return _runInPipenv(["python", "manage.py", "makemessages"]);
});

gulp.task("makemigrations", () => {
  return _runInPipenv(["python", "manage.py", "makemigrations"]);
});

gulp.task("reset", () => {
  return _runInPipenv(["python", "manage.py", "reset", "--no-input"]);
});

gulp.task("runserver", function (cb) {
  let command = ["run", "python", "manage.py", "runserver"];

  /**
   * Process any parameters. Any arguments found here will be removed from
   * the parameters list so other parameters continue to be passed to the
   * command.
   **/
  const parameters = process.argv.splice(2);
  for (let i = 0; i < parameters.length; i++) {
    /* May be included because this is the default gulp command. */
    if (parameters[i] === "runserver") {
      delete parameters[i];
    } else if (parameters[i] === "--ip") {
      /* "--ip" parameter to set the server IP address. */
      command.push(parameters[i + 1]);
      delete parameters[i];
      delete parameters[i + 1];
      i++;
    }
  }

  /* Add parameters to command, removing empty values. */
  command = command.concat(parameters.filter(String));

  spawn("pipenv", command, { stdio: "inherit" }).on("exit", cb);
});

gulp.task("generateschema", () => {
  return _runInPipenv([
    "python",
    "manage.py",
    "generateschema",
    "--title",
    "Nesture API",
    "--file",
    "openapi-schema.yml",
  ]);
});

/**
 * Gulp commands.
 */

gulp.task("clean", clean);

gulp.task("coverage", coverage);

gulp.task("docs:build", docsBuild);

gulp.task("docs:deploy", docsDeploy);

gulp.task("docs:watch", docsWatch);

gulp.task("extras", extras);

gulp.task("format", format);

gulp.task("lint", lint);

gulp.task("scripts", scripts);

gulp.task("styles", styles);

gulp.task("test", test);

gulp.task("updateglyphs", updateGlyphs);

gulp.task("watch", watch);

/**
 * Gulp compound commands.
 */

gulp.task("build", gulp.parallel("extras", "scripts", "styles"));

gulp.task(
  "updatestatic",
  gulp.series("lint", "clean", "build", "collectstatic"),
);

gulp.task("default", gulp.series("build", gulp.parallel("watch", "runserver")));
