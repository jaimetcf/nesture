# Subdirectory

Nesture's default configuration assumes deployment in to the root of a web server.
Some additional configuration is required to install Nesture in a subdirectory of a
server instead (e.g., to `http://www.example.com/nesture`).

## Minimum version

Nesture added full support for subdirectory installing in version **1.10.2**. While
it is still possible to do a subdirectory installation in older versions of Nesture
it is not recommended.

## [`SUB_PATH`](../configuration/application.md#sub_path)

Set this environment variable to the subdirectory of the Nesture installation. E.g.,
`SUB_PATH=/nesture` if the desired URL is `http://www.example.com/nesture`).

## uWSGI + NGINX configuration

When using uWSGI and NGINX (as in the [example deployment](deployment.md#example-deployment))
the following configurations are required.

_Assume the subdirectory `nesture` for configuration change examples below but this
can be anything includes multiple subdirectories (e.g., `/my/apps/nesture`). Other
paths used in these examples also assume a configuration based on the
[example deployment](deployment.md#example-deployment)._

### uWSGI

In the app configuration replace the `module` declaration with a `mount` declaration and
add the `manage-script-name` declaration and [`SUB_PATH`](../configuration/application.md#sub_path)
environment variable to the `[uwsgi]` configuration block.

```diff
- module = %(project).wsgi:application
+ mount = /nesture=%(project).wsgi:application
+ manage-script-name = true
+ env = SUB_PATH=/nesture
```

### NGINX

Alter the NGINX `server` configuration to include the desired subdirectory path in the
app (Nesture root) and media `location` declarations _and_ add a new declaration for
the static `location`.

```diff
-    location / {
+    location /nesture {
```

```diff
+    location /nesture/static {
+        alias /var/www/nesture/public/static;
+    }
```

```diff
-    location /media {
+    location /nesture/media {
```
