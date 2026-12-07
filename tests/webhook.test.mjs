import assert from "node:assert/strict";
import {createHmac, webcrypto} from "node:crypto";
import {test} from "node:test";
import {receive} from "../supabase/functions/sam-webhook/handler.mjs";

globalThis.crypto ??= webcrypto;
const time = 1796644800;
const settings = {secret:"fixture", monitor:"mon_fixture", enabled:true, author:"42"};
const rows = new Map();
const persist = async row => { if (!rows.has(row.event_id)) rows.set(row.event_id,row); };
function send(body, {timestamp=time, signature, config=settings, delivery="a", save=persist}={}) {
  const raw = JSON.stringify(body);
  const mac = signature ?? createHmac("sha256", settings.secret).update(timestamp+"."+raw).digest("hex");
  return receive(new Request("https://example.test", {method:"POST",body:raw,headers:{
    "x-twitterapis-signature": "t="+timestamp+",v1="+mac,
    "x-twitterapis-event-id":"stable-"+(body.tweet?.id_str ?? "test"),
    "x-twitterapis-delivery-id":delivery,
  }}), config, save, time*1000);
}
const video = id => ({type:"video",id_str:id,video_info:{variants:[
  {content_type:"video/mp4",url:"https://video.twimg.com/"+id+".mp4",bitrate:100},
]}});
const event = (extra={}) => ({event:"tweet.created",monitor_id:"mon_fixture",handle:"samdailey",
  tweet:{id_str:"100",user:{id_str:"42"},...extra}});

test("signed test, bad and stale signatures, missing secrets and disabled intake", async () => {
  const body = {event:"webhook.test"};
  assert.equal((await send(body)).status,204);
  assert.equal(rows.size,0);
  assert.equal((await send(body,{signature:"a".repeat(64)})).status,401);
  assert.equal((await send(body,{timestamp:time-301})).status,401);
  assert.equal((await send(body,{config:{}})).status,503);
  assert.equal((await send(event(),{config:{...settings,enabled:false}})).status,503);
});

test("author scope, retries, two native videos, and quoted media exclusion", async () => {
  assert.equal((await send(event({user:{id_str:"43"}}))).status,403);
  const body = event({full_text:"A & B\n🏀",text:"short",in_reply_to_status_id_str:"98",quoted_status:{media:[video("9")]},
    media:[video("1"),{type:"animated_gif"}],extended_entities:{media:[video("1"),video("2")]}});
  assert.equal((await send(body,{save:async () => {throw Error();}})).status,503);
  assert.equal((await send(body)).status,204);
  assert.equal((await send(body,{delivery:"b"})).status,204);
  assert.deepEqual(rows.get("stable-100").clips.map(x=>x.media_id),["7_1","7_2"]);
  assert.deepEqual(rows.get("stable-100").clips.map(x=>x.caption),["A & B\n🏀","A & B\n🏀"]);
  assert.equal(rows.get("stable-100").delivery_id,"a");
  await send(event({id_str:"101"}));
  await send(event({id_str:"102",retweeted_status:{},media:[video("3")]}));
  assert.deepEqual(rows.get("stable-101").clips,[]);
  assert.deepEqual(rows.get("stable-102").clips,[]);
});
