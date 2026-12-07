create schema if not exists sam_private;
create table sam_private.settings (
  singleton boolean primary key default true check (singleton),
  token_hash text not null
);
create table public.sam_events (
  event_id text primary key,
  delivery_id text,
  post_id text not null,
  clips jsonb not null,
  received_at timestamptz not null default now(),
  handed_off_at timestamptz
);
alter table public.sam_events enable row level security;
revoke all on public.sam_events from public, anon, authenticated;
grant insert, select on public.sam_events to service_role;

create function public.sam_queue(token text, delivered text default null)
returns jsonb language plpgsql security definer set search_path = '' as $$
begin
  if not exists (
    select 1 from sam_private.settings
    where token_hash = pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(token, 'UTF8')), 'hex')
  ) then
    raise insufficient_privilege;
  end if;
  if delivered is not null then
    update public.sam_events set handed_off_at = now()
    where event_id = delivered and handed_off_at is null;
    return 'null'::jsonb;
  end if;
  return (select coalesce(jsonb_agg(to_jsonb(batch)), '[]'::jsonb)
    from (select event_id, post_id, clips from public.sam_events
          where handed_off_at is null order by received_at, event_id limit 20) batch);
end;
$$;
revoke all on function public.sam_queue(text,text) from public;
grant execute on function public.sam_queue(text,text) to anon;
