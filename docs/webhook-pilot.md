# Sam Dailey webhook pilot

TwitterAPIs lists one public account monitor free, and webhook registration, test, and deliveries at no charge. The API reference also documents slot and capacity refusals (403 and 503). Its description of paid tiers differs from the pricing page, so verify the dashboard has an unused free slot before creating anything and stop on a capacity or billing prompt. With an eligible Supabase Free project, existing Drive allowance and Linux host, expected recurring service fees are $0 within quotas. Supabase bills Edge invocations by usage tier, including unsuccessful requests. [TwitterAPIs pricing](https://www.twitterapis.com/pricing) · [Monitor reference](https://docs.twitterapis.com/docs/reference/monitoring/monitor-post) · [Supabase invocation limits](https://supabase.com/docs/guides/platform/manage-your-usage/edge-function-invocations)

## Authorized setup

Use a terminal with Supabase CLI login and an authorized project reference. Use a private directory outside the checkout for secrets, with shell tracing disabled. The commands below use Bash, curl, jq, and OpenSSL. Enter the TwitterAPIs key interactively. The webhook secret appears only on registration.

```bash
set -e
umask 077
read -rp 'Supabase project ref: ' REF
supabase link --project-ref "$REF"
supabase db push
supabase functions deploy sam-webhook --project-ref "$REF"
CALLBACK="https://$REF.supabase.co/functions/v1/sam-webhook"
API=https://api.twitterapis.com/twitter
PRIVATE=$(mktemp -d)
read -rsp 'TwitterAPIs API key: ' API_KEY; echo
printf 'Authorization: Bearer %s\n' "$API_KEY" > "$PRIVATE/provider-header"
unset API_KEY
provider() { curl --fail-with-body -sS -H @"$PRIVATE/provider-header" -H 'Content-Type: application/json' "$@"; }
provider "$API/monitor"
provider "$API/monitor/health"
```

Confirm there is room for Sam on the free plan. Then register the callback and check the signed test before creating the monitor.

```bash
provider -X POST "$API/webhook" --data "$(jq -nc --arg url "$CALLBACK" '{url:$url}')" > "$PRIVATE/webhook.json"
WEBHOOK=$(jq -er .id "$PRIVATE/webhook.json")
jq -er '"SAM_WEBHOOK_SECRET="+.secret' "$PRIVATE/webhook.json" > "$PRIVATE/edge.env"
printf 'SAM_WEBHOOK_ENABLED=false\n' >> "$PRIVATE/edge.env"
supabase secrets set --project-ref "$REF" --env-file "$PRIVATE/edge.env"
provider -X POST "$API/webhook/$WEBHOOK/test"
```

Expect `delivered: true` and `status_code: 204`, with zero queue entries. Then create only the Sam monitor.

```bash
MONITOR=$(provider -X POST "$API/monitor" --data "$(jq -nc --arg id "$WEBHOOK" '{handle:"SamDailey",include_replies:true,webhook_ids:[$id]}')" | jq -er .id)
supabase secrets set --project-ref "$REF" "SAM_MONITOR_ID=$MONITOR" SAM_WEBHOOK_ENABLED=true
provider "$API/monitor/$MONITOR/health"
```

If you already know Sam's verified numeric author ID, also set `SAM_AUTHOR_ID` with `supabase secrets set --project-ref "$REF" "SAM_AUTHOR_ID=$AUTHOR_ID"`. Otherwise the signed monitor ID, watched handle and post author's handle must match. The callback alone has the JWT exemption and verifies the provider signature. [Payload contract](https://docs.twitterapis.com/docs/reference/monitoring/webhook-delivery-payload) · [Signed test](https://docs.twitterapis.com/docs/reference/monitoring/webhook-id-test) · [Supabase external webhook auth](https://supabase.com/docs/guides/functions/auth)

Generate one scoped random token. Run the emitted hash-only SQL in the authorized project's SQL Editor. The queue RPC can list pending events and mark handoff. The public key alone grants neither action nor table access.

```bash
QUEUE_TOKEN=$(openssl rand -hex 32)
HASH=$(printf '%s' "$QUEUE_TOKEN" | openssl dgst -sha256 -r | cut -d ' ' -f 1)
printf "insert into sam_private.settings(token_hash) values ('%s') on conflict (singleton) do update set token_hash=excluded.token_hash;\n" "$HASH"
read -rsp 'Supabase publishable key: ' PUBLIC_KEY; echo
printf 'SAM_QUEUE_URL=https://%s.supabase.co\nSAM_QUEUE_PUBLIC_KEY=%s\nSAM_QUEUE_TOKEN=%s\n' "$REF" "$PUBLIC_KEY" "$QUEUE_TOKEN" > "$PRIVATE/worker.env"
unset QUEUE_TOKEN
```

Transfer `worker.env` securely to the Linux host at `/etc/sam-archive/queue.env` with root ownership and mode 0600. Add `EnvironmentFile=/etc/sam-archive/queue.env` under `[Service]` via `sudo systemctl edit sam-archive.service`. Add `webhook_queue_enabled = true` to the worker TOML, then run:

```sh
sudo systemctl daemon-reload
sudo systemctl start sam-archive.service
sudo journalctl -u sam-archive.service -n 100 --no-pager
```

Keep one worker. Interrupted handoff leaves the event readable until SQLite commits and the ACK succeeds. Missing MP4/identity generates a manual follow-up warning. Expired MP4s use the existing bounded retries and failed state. Check queue health in SQL Editor:

```sql
select max(received_at) as last_event,
       count(*) filter (where handed_off_at is null) as pending,
       min(received_at) filter (where handed_off_at is null) as oldest_pending
from public.sam_events;
```

Check retry and failed jobs via `sqlite3 /var/lib/sam-archive/archive.sqlite3 "SELECT id,post_id,media_id,state,error FROM jobs WHERE state IN ('retry','failed');"`, adapting the database path to the worker TOML. On a real qualifying Sam video reply, correlate the post ID in the provider delivery log, queue, and archive key. Verify that key in Drive and run the existing Mac LaunchAgent to check for the same dated file on Desktop.

To pause new events, use `provider -X POST "$API/monitor/$MONITOR" --data '{"status":"paused"}'`. To pause Linux collection while keeping the queue, set `webhook_queue_enabled = false`. Queue metadata stays in Supabase for diagnostics. Review its size against your free allowance. Keep the private setup files in secure storage.

## Fixture verification

Baseline and final manual demos both yielded H.264, one archived copy, and zero second-poll jobs. `PYTHONPATH=src python3 -m unittest discover -s tests -v` passed 11 tests and `node --test tests/webhook.test.mjs` passed 2. `PYTHONPATH=src python3 -m compileall -q src tests` passed. The queue fixture reached `Sam Dailey/2026-01-01/123_7_456.mp4` with a UTC timestamp immediately before Eastern midnight. The HTTPS media transfer and hosted database were represented by fixtures. Live signed delivery, Sam reply coverage, Drive and Mac pickup await project and provider authorization.
