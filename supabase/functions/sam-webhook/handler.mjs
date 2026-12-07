const enc = new TextEncoder();
const limit = 65536;
const list = value => Array.isArray(value) ? value : [];
const id = value => typeof value === "string" && /^\d{1,24}$/.test(value);

function playable(variant) {
  try {
    const url = new URL(variant.url);
    return variant.content_type === "video/mp4" &&
      url.origin === "https://video.twimg.com" && !url.username && !url.password &&
      url.pathname.endsWith(".mp4") && variant.url.length <= 2048;
  } catch { return false; }
}

export function normalize(tweet) {
  const references = list(tweet.referenced_tweets);
  if (tweet.retweeted_status || tweet.retweeted_status_result || tweet.retweeted_tweet ||
      references.some(ref => ref?.type === "retweeted") || /^RT @/.test(tweet.full_text ?? tweet.text ?? "")) return [];
  const clips = new Map();
  for (const media of [...list(tweet.extended_entities?.media), ...list(tweet.media)]) {
    if (media?.type !== "video") continue;
    const variants = list(media.video_info?.variants).filter(playable);
    const best = variants.sort((a,b) => (Number(b.bitrate)||0)-(Number(a.bitrate)||0))[0];
    const pathId = String(best?.url ?? media.media_url_https ?? "").match(/\/(?:ext_tw_video(?:_thumb)?|amplify_video(?:_thumb)?)\/(\d+)\//)?.[1];
    const mediaId = media.media_key ?? (id(media.id_str ?? pathId) ? "7_" + (media.id_str ?? pathId) : null);
    if (!mediaId || !/^7_\d{1,24}$/.test(mediaId)) {
      clips.set("unidentified", {media_id: null, url: null});
    } else if (best || !clips.has(mediaId)) {
      clips.set(mediaId, {media_id: mediaId, url: best?.url ?? null});
    }
  }
  return [...clips.values()];
}

export async function receive(req, settings, persist, now = Date.now()) {
  const reply = status => new Response(null, {status});
  if (req.method !== "POST") return reply(405);
  if (!settings.secret) return reply(503);
  const signature = req.headers.get("x-twitterapis-signature") ?? "";
  const match = /^t=(\d{10}),v1=([a-fA-F0-9]{64})$/.exec(signature);
  if (!match || Math.abs(now / 1000 - Number(match[1])) > 300) return reply(401);
  if (Number(req.headers.get("content-length")) > limit) return reply(413);
  const prefix = enc.encode(match[1] + ".");
  const message = new Uint8Array(limit + prefix.length);
  message.set(prefix);
  let length = prefix.length;
  try {
    if (req.body) {
      const reader = req.body.getReader();
      while (true) {
        const {done, value} = await reader.read();
        if (done) break;
        if (length + value.length > message.length) {
          await reader.cancel();
          return reply(413);
        }
        message.set(value,length);
        length += value.length;
      }
    }
  } catch { return reply(400); }
  const key = await crypto.subtle.importKey("raw", enc.encode(settings.secret), {name:"HMAC",hash:"SHA-256"},false,["verify"]);
  const mac = Uint8Array.from(match[2].match(/../g), part => parseInt(part,16));
  if (!await crypto.subtle.verify("HMAC", key, mac, message.subarray(0,length))) return reply(401);
  let body;
  try { body = JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(message.subarray(prefix.length,length))); }
  catch { return reply(400); }
  if (body?.event === "webhook.test") return reply(204);
  if (!settings.enabled || !settings.monitor) return reply(503);
  const tweet = body?.tweet;
  const author = tweet?.user ?? tweet?.author;
  const authorId = author?.id_str ?? author?.id ?? tweet?.author_id;
  const handle = author?.screen_name ?? author?.username ?? author?.userName;
  const postId = tweet?.id_str ?? tweet?.id;
  if (body?.event !== "tweet.created" || body.monitor_id !== settings.monitor ||
      body.handle !== "samdailey" || !id(postId) || author?.protected ||
      (settings.author ? authorId !== settings.author : String(handle).toLowerCase() !== "samdailey")) return reply(403);
  const eventId = req.headers.get("x-twitterapis-event-id");
  const deliveryId = req.headers.get("x-twitterapis-delivery-id");
  if (!eventId || eventId.length > 128 || (deliveryId?.length ?? 0) > 128) return reply(400);
  try {
    const caption = [tweet.full_text, tweet.fullText, tweet.text].find(value => typeof value === "string");
    const published = tweet.created_at ?? tweet.createdAt;
    const clips = normalize(tweet).map(clip => ({...clip, caption:caption ?? null,
      published_at:typeof published === "string" ? published : null}));
    await persist({event_id:eventId,delivery_id:deliveryId,post_id:postId,clips});
    return reply(204);
  } catch { return reply(503); }
}
