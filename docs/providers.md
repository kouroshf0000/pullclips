# Provider notes (verified 2026-12-07)

## X discovery

Official X access is disabled by default. The current official pricing page lists usage-based credits: Post Read is $0.005 per resource and User Read is $0.010 per resource. In the Developer Console, fund only the amount you explicitly approve and use its consumption controls/alerts; do not enable this source until a real poll confirms the timeline window, original/reply/quote behavior, and at least one video reply. With no authorized account here, live coverage and the stable numeric ID for `SamDailey` remain pending.

The fixture-tested adapter requests `/2/users/{id}/tweets`, includes replies, rejects plain reposts, reads only attachments directly on the author's post, chooses the highest bitrate MP4 variant, supports multiple videos, and advances `since_id` only after pagination finishes. API failures and job retries remain independent.

RSSHub is an alternate only if the user's X authorization permits it. Self-host it and configure `TWITTER_AUTH_TOKEN`; never send that cookie to GitHub, a public RSSHub instance, or a hosted downloader. The current route is `/twitter/user/SamDailey/includeReplies=1&includeRts=0`. Verify it with an authored original, quote, and a real video reply before enabling a future adapter. No suitable live reply was available here, so reply coverage is pending.

Sources: [X pricing](https://developer.x.com/), [X pagination](https://docs.x.com/xdks/python/pagination), [RSSHub route source](https://github.com/DIYgod/RSSHub/blob/master/lib/routes/twitter/namespace.ts).

## Oracle Always Free

Provisioning is intentionally not automated. In the OCI Console choose an **Always Free eligible** Ubuntu/Oracle Linux VM in the tenancy home region and stay within the displayed Always Free compute and block-volume allowances. Capacity is not guaranteed. Oracle documents possible idle reclamation when CPU and network (plus memory for A1) stay under 20% across seven days. Keep the repository in private GitHub and archive media in Drive; copy the SQLite state backup separately. If reclaimed, create a replacement eligible VM, clone, install, restore state, reauthorize rclone, and enable the timer.

Source: [Oracle Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm).

## Optional Supabase pilot

The 2026-12-07 Free limits are 1 GB stored, 5 GB uncached plus 5 GB cached egress, and 50 MB per file; inactive Free projects may pause. The repository does not add a Supabase backend because Drive is already the tested default and these limits are tight for video. To pilot manually after Drive succeeds: create a private bucket, upload one clip under `Sam Dailey/YYYY-MM-DD/<post>_<media>.<ext>`, reject anything over 50 MB before transfer, and issue the Mac only short-lived/read-scoped access through supported Storage policies. Never place a service-role or S3 secret on the Mac. Leave the spool original untouched on any rejection.

Sources: [Supabase pricing](https://supabase.com/pricing), [upload limits](https://supabase.com/docs/guides/storage/uploads/file-limits), [egress](https://supabase.com/docs/guides/storage/serving/bandwidth).
