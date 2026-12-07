# Sam Dailey video archiver

An outbound-only, durable video pipeline for an always-on Linux worker. Manual Google Drive inbox files work while the Mac is off. Finished files are validated with ffprobe, dated at their first successful validation in `America/New_York`, uploaded without overwrite, and later copied one-way to `~/Desktop/Sam Dailey/`.

Automatic X discovery exists behind a disabled switch and is fixture-tested; it is **not operationally verified** without paid/approved X credentials. A bare X URL is stored only as metadata and is rejected by the generic downloader.

## Credential-free demo

Prerequisites: Python 3.11+, FFmpeg/ffprobe. From the repository root:

```sh
PYTHONPATH=src python3 -m sam_archive.cli demo
```

Expected: ffprobe prints a video codec, JSON prints a path like `Sam Dailey/YYYY-MM-DD/<hash>_<hash>.mp4`, `archived_copies` is `1`, and `second_new_jobs` is `0`. The demo generates its own one-second clip and uses temporary folders named as the phone inbox, cloud archive, and Desktop. Preserve the demonstration for inspection with `--keep '/tmp/Sam Dailey Demo'`.

Run all local checks:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m compileall -q src tests
git diff --check
```

## Local operation

Install in a virtual environment, copy `config.example.toml` to the ignored `config.local.toml`, and use absolute production paths.

```sh
python3 -m venv .venv
.venv/bin/pip install .
.venv/bin/sam-archive enqueue --config config.local.toml '/absolute/path/to/video.mp4' --post-id 123 --media-id media_1
.venv/bin/sam-archive enqueue --config config.local.toml 'https://authorized.example/video-page'
.venv/bin/sam-archive poll --config config.local.toml --no-remote-inbox
```

The URL must be explicitly authorized and supported by yt-dlp. Source files are copied, never moved. A JSON file placed in the inbox may contain `{"url":"https://authorized.example/...","post_id":"...","media_id":"..."}`. Video files placed directly in the inbox use stable content-hash IDs.

## Google Drive setup

For a Mac-only installation, skip the Linux and Drive setup and run
`python3 scripts/install_mac_worker.py` from a stable checkout on the Mac.
Drop completed video files into
`~/Library/Application Support/Sam Dailey Archiver/Inbox/`. The user agent
checks every five minutes while signed in and writes directly to
`~/Desktop/Sam Dailey/YYYY-MM-DD/`. No separate sync is required for that Mac.
Run immediately with `launchctl kickstart gui/$(id -u)/com.samdailey.archive-worker`.
Check service status with `launchctl print gui/$(id -u)/com.samdailey.archive-worker`
and inspect `worker-error.log` next to the local configuration.
The Mac must be awake for downloads. If the optional webhook pilot is enabled
later, its remote queue can retain events while the Mac is offline.

Keep the private phone inbox outside `My Drive/Sam Dailey/`, for example `My Drive/Sam Dailey Inbox/`. Install rclone on the Linux worker and run `rclone config` interactively. Create:

- `sam-drive`: worker archive writer, preferably Drive scope `drive.file`. Because this scope only sees files created by that rclone identity, let the worker create the `Sam Dailey` archive tree.
- `sam-inbox`: worker inbox reader. Phone uploads created by Google Drive are not visible to `drive.file`, so use the narrowest workable read scope, normally `drive.readonly`, and point `remote_inbox` at `sam-inbox:Sam Dailey Inbox`.
- On the Mac, independently create `sam-drive-ro` with `drive.readonly`. Do not copy the Linux writer token to the Mac.

Set restrictive permissions:

```sh
chmod 600 /home/sam-archive/.config/rclone/rclone.conf
chmod 700 /var/lib/sam-archive
rclone --config /home/sam-archive/.config/rclone/rclone.conf lsd sam-inbox:'Sam Dailey Inbox'
rclone --config /home/sam-archive/.config/rclone/rclone.conf lsd sam-drive:
```

Expected: the first command lists the inbox; the second succeeds (it may initially be empty). Never commit either rclone config. The worker first copies new inbox objects to its private local cache with `--ignore-existing`; it does not delete the Drive inbox.

## Linux deployment

Use an existing always-on Debian/Ubuntu/Oracle Linux host first. Install Python, FFmpeg, yt-dlp, rclone, clone the private repository to `/opt/sam-archive`, create a locked-down `sam-archive` user, virtualenv, `/etc/sam-archive/config.toml`, and `/var/lib/sam-archive`. Adjust paths in the supplied unit if needed, then:

```sh
sudo cp deploy/systemd/sam-archive.service deploy/systemd/sam-archive.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now sam-archive.timer
sudo systemctl start sam-archive.service
sudo systemctl status sam-archive.service sam-archive.timer
sudo journalctl -u sam-archive.service -n 100 --no-pager
```

The timer is persistent, starts after boot, and defaults to five minutes. The exact scheduled entry point can be tested manually with `sudo systemctl start sam-archive.service`; expected status is `0/SUCCESS`. Set journald limits such as `SystemMaxUse=100M` in `/etc/systemd/journald.conf` and restart journald to bound logs. The worker has no inbound application port.

For Oracle Always Free, create nothing until you authorize it. If authorized, select an eligible VM in the tenancy home region and remain within the console's displayed free allowances. Capacity/eligibility varies and idle instances may be reclaimed. Recovery is: provision a replacement, clone private Git, restore the SQLite state backup, reauthorize rclone, and enable the timer. Details and current references are in [docs/providers.md](docs/providers.md).

Back up the SQLite database only after a consistent SQLite backup (`sqlite3 state/archive.sqlite3 '.backup backup.sqlite3'`), separately from media. A lost database can be rebuilt by re-presenting inbox sources, but it contains the authoritative first-validation date.

## Mac one-way mirror

Install rclone and create the read-only `sam-drive-ro` remote first. Generate one user LaunchAgent using absolute paths (replace the username and rclone location):

```sh
python3 scripts/generate_launch_agent.py \
  --rclone /opt/homebrew/bin/rclone \
  --config '/Users/YOU/.config/rclone/rclone.conf' \
  --remote 'sam-drive-ro:Sam Dailey' \
  --desktop '/Users/YOU/Desktop/Sam Dailey' \
  --lock '/Users/YOU/Library/Caches/com.samdailey.archive-sync.lock' \
  --log '/Users/YOU/Library/Logs/sam-dailey-sync.log' \
  --output '/Users/YOU/Library/LaunchAgents/com.samdailey.archive-sync.plist'
plutil -lint '/Users/YOU/Library/LaunchAgents/com.samdailey.archive-sync.plist'
launchctl bootstrap gui/$(id -u) '/Users/YOU/Library/LaunchAgents/com.samdailey.archive-sync.plist'
```

Run now, inspect, and uninstall:

```sh
launchctl kickstart -k gui/$(id -u)/com.samdailey.archive-sync
launchctl print gui/$(id -u)/com.samdailey.archive-sync
tail -100 '/Users/YOU/Library/Logs/sam-dailey-sync.log'
launchctl bootout gui/$(id -u) '/Users/YOU/Library/LaunchAgents/com.samdailey.archive-sync.plist'
rm '/Users/YOU/Library/LaunchAgents/com.samdailey.archive-sync.plist'
```

It runs at login and every five minutes; launchd's next run provides wake/reconnect catch-up. A lock directory prevents overlap. It uses `rclone copy --ignore-existing`, never `sync`, so remote deletion does not remove local files and differing existing local files are left in place. macOS may request Desktop access for `/bin/sh` or rclone on the first actual LaunchAgent run; approve it, run-now, and confirm a dated file appears. This permission cannot be verified without the Mac session.

## Failure behavior and limits

- One worker claims one SQLite job at a time. Interrupted `processing`/`uploading` jobs return to pending at startup.
- The deterministic remote path is probed before upload. Matching size (and hash when Drive supplies one) is accepted; differing content raises a conflict and is never overwritten.
- Attempts default to five, exponential retry delay is bounded at five minutes, transfers default to 30 minutes, and spool usage defaults to 20 GiB. Change these in local config.
- Quota, authorization, network, conflict, or validation failure leaves the source and private spool intact and records a concise error in SQLite.

## X discovery status

The separate TwitterAPIs push pilot is disabled by default. Follow the [webhook pilot runbook](docs/webhook-pilot.md) for setup, signed testing, and rollback.

`discovery_enabled = false` is the shipped setting for the separate official X adapter. It includes replies, excludes plain reposts, and advances its checkpoint only after all pages succeed. Live enablement requires an approved X developer project, explicitly authorized credits, Sam's stable numeric ID, and a bearer token stored outside Git. See [provider notes](docs/providers.md) for details.

## Video delivery

New clips default to MP4. Set `delivery_format = "mov"` in the Linux worker TOML for MOV. FFmpeg preserves compatible streams and converts others as needed. The existing Mac copy puts each finished clip under `~/Desktop/Sam Dailey/YYYY-MM-DD/`.

## Expected cost and simplest setup

With an already-owned always-on Linux machine, existing Google Drive allowance, private GitHub repository, and free local tools: **$0 recurring service fees**. Oracle can also be $0 only when the account/region/resource is eligible and stays inside Always Free allowances. Official X discovery costs usage credits and remains off. Supabase is optional and not implemented as a storage target.

Simplest sequence: run the demo → install on the existing Linux host → create the two private rclone remotes → upload one short phone clip to `Sam Dailey Inbox` → run one systemd poll → confirm `My Drive/Sam Dailey/YYYY-MM-DD/...` → install the read-only Mac LaunchAgent → run-now and confirm the matching Desktop path.
