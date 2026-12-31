# Running Dobby

How to back it up, restore it, upgrade it, change its keys and move it. Every command on this page
was run once, on Linux with Docker Engine 29, unless it says otherwise. None has been run on Docker
Desktop.

Run the commands in the folder that holds `compose.yaml`. They have to name the same compose files
and profiles that you start Dobby with. That happens by itself when these are in `.env`, as
`COMPOSE_FILE` and `COMPOSE_PROFILES`; otherwise repeat the options `-f` and `--profile` each time.

## What holds your data

| Volume | Holds | Back it up? |
|---|---|---|
| `database` | Jobs, their records, people, settings, encrypted credentials | Yes |
| `blobs` | The contents of files, named by their hash | Yes |
| `keys` | The master key that encrypts the credentials in the database | Yes, and keep it as safe as a password |
| `workspaces` | The sandbox's working folders. Made again from the records when needed | No |
| `sandbox-token` | A token the sandbox makes when it first starts | No |
| `eval-results` | Results of prompt measurements | If you want to keep them |

Docker names them after the project: `dobby_database` and so on. `.env` belongs to the backup too.

`database` and `blobs` belong together, and both hold the same mark to show it. Always back up and
restore the two of one installation. While the marks differ, Dobby works and deletes no file: see
[below](#when-files-and-database-do-not-belong-together).

A database without its `keys` volume still has all jobs, but the keys of gateways, the tokens of
MCP servers and the addresses of webhooks no longer open, and have to be entered again.

## Backup

```sh
docker compose stop api worker
docker compose exec -T db pg_dump -U dobby -d dobby --format=custom > dobby-db.dump
docker compose run --rm --no-deps -T api tar -C /data -cf - blobs keys > dobby-files.tar
docker compose start api worker
```

Stopping the API and the worker first makes the database and the files agree with each other.
Jobs that were running go on where they stopped.

The two files and `.env` contain your keys. Keep them where only you can read them. Check that
neither file is empty.

On Windows, run the commands on this page in `cmd`. PowerShell knows no `<`, and its older versions
change binary data that passes through `>`, so that the backup would be unreadable. Git Bash turns
`/data` into a folder of Windows. None of this has been tried on Windows.

## Restore

Into an installation whose volumes are empty, or whose content you want to replace. **Everything in
the present database is deleted**, also what is newer than the backup:

```sh
docker compose down
docker compose up -d --wait db
docker compose run --rm --no-deps -T api tar -C /data -xf - < dobby-files.tar
docker compose exec -T db pg_restore -U dobby -d postgres --clean --if-exists --create --exit-on-error < dobby-db.dump
docker compose up -d
```

If `pg_restore` reports an error, do not start Dobby: solve it and run that line again. Files that
only jobs newer than the backup had are deleted from `blobs` within an hour of starting, once they
are a day old, because nothing in the restored database refers to them. If you may still need them,
copy the volume first.

What was sent since the backup is not known any more. An email or an order that somebody approved
after it can wait for approval once more, so see whether it went out before you say yes.

The order of the two does not matter, and neither does it if Dobby was started in between: it does
not delete files beside a database that is not theirs. Do not copy files into `blobs` while Dobby
is running.

A new, empty `database` volume takes its password from `.env`. An old one keeps the password it
was made with, so `.env` has to hold that one.

Check it under Setup, Health, and refresh a gateway under Setup, Gateways: if it answers, the
master key matches the database.

## When files and database do not belong together

Setup, Health then shows a line **Clean-up** that says so, and the log of the worker repeats it
every hour. It happens when the `database` volume was lost or is new, when only one of the two was
restored, or when `blobs` was copied without the file `installation` that lies in it. Everything
else works. Only the contents of files are kept, also those of jobs that you delete.

- **You have a backup of the database that belongs to the files.** Restore it, as above. The line
  disappears, and nothing is lost.
- **There is no such backup, or you want to start anew and keep these volumes.** Then only you can
  say that the files may go. This says how many of them nothing in the present database refers to:

  ```sh
  docker compose exec api python -m dobby.store.accept_files
  ```

  The same with `--yes` at the end accepts the files as they are. From then on Dobby cleans up as
  usual: within an hour it **deletes for good** every file older than a day that no job in the
  present database uses. Copy the volume first if you are not sure.

Two installations must never share one `blobs` volume. The one that the files belong to does not
know which of them the other needs, and deletes those.

To start anew with nothing at all, remove the volumes instead: `docker compose down -v`. If you
remove only the `blobs` volume, there is nothing to accept: an empty one is taken as it is, and the
files of your jobs are gone.

## Moving to another machine

1. Make a backup on the old machine, and stop Dobby there: `docker compose down`.
2. Copy this repository, `.env`, `dobby-db.dump` and `dobby-files.tar` to the new machine.
3. Restore there, as above. The first `docker compose` command builds the images.

Gateways on the old machine itself (`host.docker.internal`) have to exist on the new one too.
The backup does not depend on the processor: one made on an Intel machine can be restored on Apple
silicon. This follows from the formats and has not been tried.

## Upgrade

```sh
# make a backup first
git pull
docker compose up -d --build
```

The API applies changes to the database when it starts, and the worker waits until it has. Jobs
that were running are picked up again. If the worker and the API come from different versions,
Setup, Health says so.

There is no way back to an older version other than its own files and the backup made before: check
out the old version, [restore](#restore) the backup, and start with `docker compose up -d --build`.

Every version upgrades a database made by any earlier one that could run jobs, development versions
included, and keeps the jobs with their rounds, files and results. The changes are applied together
or not at all: if the upgrade is interrupted, the database is as it was, and the next start begins
the upgrade again.

If you already started a newer version on an older database and saw errors, for example on a page
that did not open, there is nothing to repair and no volume to remove. Upgrade as above. What the
jobs of a very old version never recorded cannot be added: checks are missing from their earlier
rounds. Memories that had been retired or had run out are not kept, nor are old notices.
When you accept something in an old job, checks that have changed since may ask to be made again.

After an upgrade from a very old version, Setup, Health may say that the files do not say which
database they belong to. If you restored or moved neither of the two, they belong together: accept
them as described [above](#when-files-and-database-do-not-belong-together).

The search, `searxng`, uses the one version that Dobby was tested with, and a new version of Dobby
may bring another. When a search engine changes and searches begin to fail before that, choose a
newer tag of `searxng/searxng` from Docker Hub, write it in `compose.yaml`, and run
`docker compose up -d searxng`. Moving on in this way was not tried here.

## How large a file may be

A file that is handed over may have up to 250 MB, or less if you set `DOBBY_MAX_UPLOAD_MB` in
`.env`. A program that sends it as a form (`POST /api/files`) is limited to 50 MB;
`PUT /api/files?name=…` with the file as the body takes the full size. Everything else that is sent to
the API may have up to 2 MB. Of a long text, Dobby reads the first 5,000,000 characters itself, and
the row of the file says so; programs in the sandbox have all of it.

The API may use 2 GB of memory and the worker 3 GB (`mem_limit` in `compose.yaml`). Files that are
handed over are not held in it. What takes memory is reading them, in at most two processes at a
time, and making downloads, in as many again. If memory runs out, one of these is ended and not the
API. The sandbox may have 1536 processes (`pids_limit`): set that too if you use your own compose
file. A result that would take too much memory to open is refused when the agent hands it in: a zip
or Office file that unpacks to more than 512 MB, or to more than a hundred times its size, and a
workbook of more than about 1.1 million filled cells. A longer table can be handed over as CSV.

## Changing keys

### The key of a gateway

Enter the new key under Setup, Gateways. If the gateway came from `.env` and nobody has changed it
in the app since, change the key in `.env` and run `docker compose up -d`.

Search and mail keys exist only in `.env`: change them there and run `docker compose up -d`.

### The master key

The master key file can hold several keys. New credentials are encrypted with the current one, and
older ones stay readable as long as their key is in the file. Make a backup first: if the file is damaged, no
stored credential opens. To add a key and make it current:

```sh
docker compose exec -T api python -c "import base64, json, pathlib, secrets; path = pathlib.Path('/data/keys/master.json'); ring = json.loads(path.read_text()); new = max(map(int, ring['keys'])) + 1; ring['keys'][str(new)] = base64.b64encode(secrets.token_bytes(32)).decode(); ring['current'] = new; path.write_text(json.dumps(ring)); print('Master key', new, 'is now the current one.')"
docker compose restart api worker
```

Existing credentials are not encrypted again by this. To move one to the new key, enter it again
in the app. Do not remove an old key from the file while anything may still need it: Dobby then
says that a stored credential needs a master key that is not there. Make a new backup afterwards,
because an older backup of `keys` does not hold the new key.

If you think the master key was copied, a new master key is not enough: whoever has the old one
and an old copy of the database can read the credentials in it. Replace those credentials at the
services that issued them.

### Changing the database password

`DOBBY_DB_PASSWORD` in `.env` sets the password only when the database is first made. Later:

```sh
docker compose exec -T db psql -U dobby -d dobby -c "ALTER USER dobby PASSWORD 'the-new-password'"
```

Then put the same password in `.env` and run `docker compose up -d`. Use letters, digits, `-` and
`_` only, because the password becomes part of an address. A backup does not hold this password.

### Passcodes

An owner sets and changes passcodes under Setup, People, and tells each person theirs. A new
passcode ends that person's sessions. Passcodes are at least 8 characters. After five wrong ones in
a row, the name is locked for 30 seconds, then longer, up to 15 minutes.

Whoever can reach the page can lock a name in this way, and keep it locked. Those who are signed in
stay so. To let everybody try again at once:

```sh
docker compose exec -T db psql -U dobby -d dobby -c "UPDATE people SET failed_sign_ins = 0, locked_until = NULL"
```

If it goes on, keep the stranger out: with `DOBBY_BIND`, a firewall, or the proxy in front.

If no owner can sign in any more, remove all passcodes. Dobby then again treats whoever opens the
page as the owner, so do it only while `DOBBY_BIND` is `127.0.0.1`:

```sh
docker compose exec -T db psql -U dobby -d dobby -c "UPDATE people SET passcode_hash = NULL; DELETE FROM sessions"
```

## Letting other people in

1. Give every person a passcode (Setup, People). Until one person has a passcode, nobody is asked
   to sign in, and everybody is the owner.
2. In `.env`, set `DOBBY_BIND=0.0.0.0` and list the names people will type in
   `DOBBY_ALLOWED_HOSTS`, for example `["dobby.local"]`. `docker compose up -d`.
3. Dobby itself speaks plain HTTP. On anything but a trusted network, put a reverse proxy with TLS
   in front of it. It has to pass the `Host` header on unchanged and must not buffer `/api/events`.
   This arrangement has not been tried.

## Looking at what it does

```sh
docker compose ps
docker compose logs -f api worker
docker compose logs --tail 200 sandbox searxng
```

Logs are one JSON object for each line, and credentials are filtered out of them.
`DOBBY_LOG_LEVEL=DEBUG` in `.env` says more.

`GET /api/health` answers without signing in and says whether the API and its database work.
Setup, Health shows the database, the worker, the gateways, the sandbox with its isolation, the
search providers and whether mail is set up. If the stored files are not those of the database, it
says that too.

## Removing Dobby

```sh
docker compose --profile demo --profile evals down -v --rmi all
```

This deletes the containers, all volumes with everything in them, and the images. Delete `.env`
and any backups yourself. `--rmi all` also removes the images of Postgres and SearXNG, unless
something else is using them. `down -v` was run here; `--rmi all` was not.
