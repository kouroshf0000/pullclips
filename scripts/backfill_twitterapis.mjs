// One-time, bounded read using an existing TwitterAPIs credit balance.
import {readFileSync, writeFileSync} from "node:fs";
import {normalize} from "../supabase/functions/sam-webhook/handler.mjs";

const key = readFileSync(0,"utf8").trim();
const [first, output] = process.argv.slice(2);
if (!key || !first || !output) throw Error("Provide API key on stdin, first page file and output path");
const cutoff = Date.now() - 7 * 86400000;
const events = new Map();
const cursors = new Set();
let page = JSON.parse(readFileSync(first,"utf8"));
let pageCount = 0;
let complete = false;
try {
  while (++pageCount <= 100) {
    if (!Array.isArray(page.tweets) || page.partial) throw Error("Provider returned an incomplete timeline page");
    let reached = false;
    for (const post of page.tweets) {
      const timestamp = Date.parse(post.created_at);
      if (!Number.isFinite(timestamp)) throw Error("Unknown tweet date");
      if (timestamp < cutoff) { reached = true; continue; }
      const author = post.author ?? post.user;
      const handle = author?.username ?? author?.screen_name;
      if (handle?.toLowerCase() !== "samdailey" || author.protected || post.is_retweet) continue;
      const id = post.id_str ?? post.id;
      if (typeof id !== "string" || !/^\d{1,24}$/.test(id)) continue;
      const clips = normalize(post).map(clip => ({...clip,
        caption:post.full_text ?? post.fullText ?? post.text ?? null, published_at:post.created_at}));
      if (clips.length) events.set(id,{event_id:"backfill:"+id,post_id:id,clips});
    }
    const cursor = page.next_cursor;
    if (reached || !cursor || !page.tweets.length) { complete = true; break; }
    if (cursors.has(cursor) || pageCount === 100) break;
    cursors.add(cursor);
    const url = new URL("https://api.twitterapis.com/twitter/user/tweets");
    url.search = new URLSearchParams({username:"SamDailey",cursor});
    const result = await fetch(url,{headers:{Authorization:"Bearer "+key},redirect:"error",
                                  signal:AbortSignal.timeout(20000)});
    if (!result.ok) throw Error("Timeline returned HTTP "+result.status);
    page = await result.json();
  }
} finally {
  writeFileSync(output,JSON.stringify([...events.values()]),{mode:0o600});
  console.log(JSON.stringify({pages:Math.min(pageCount,100), posts:events.size,
    playable:[...events.values()].flatMap(event=>event.clips).filter(clip=>clip.url).length,complete}));
}
