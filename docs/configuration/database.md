# Database

Nesture requires PostgreSQL.

## `DATABASE_URL`

_Default:_ `postgres://nesture:nesture@127.0.0.1:5432/nesture`

The connection string of the database. The default matches the local Postgres
service in `docker-compose.yml`, and is for development only. Set this variable
everywhere else.

Add options as query parameters, for example `?sslmode=require` for a hosted
database such as Neon.

## `POSTGRES_PORT`

_Default:_ `5432`

Used only by `docker-compose.yml`: the port on your machine for the local
database. If you change it, change the port in `DATABASE_URL` too.
