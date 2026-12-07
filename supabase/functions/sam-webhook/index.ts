import { receive } from "./handler.mjs";

const env = (name: string) => Deno.env.get(name);
Deno.serve(req => receive(req, {
  secret: env("SAM_WEBHOOK_SECRET"),
  enabled: env("SAM_WEBHOOK_ENABLED") === "true",
  monitor: env("SAM_MONITOR_ID"),
  author: env("SAM_AUTHOR_ID"),
}, async row => {
  const key = env("SUPABASE_SERVICE_ROLE_KEY");
  const base = env("SUPABASE_URL");
  if (!key || !base) throw new Error("Missing database configuration");
  const result = await fetch(base + "/rest/v1/sam_events?on_conflict=event_id", {
    method: "POST",
    headers: {apikey:key, Authorization:"Bearer " + key,
      "Content-Type":"application/json", Prefer:"resolution=ignore-duplicates,return=minimal"},
    body: JSON.stringify(row),
    signal: AbortSignal.timeout(5000),
  });
  if (!result.ok) throw new Error("Queue unavailable");
}));
