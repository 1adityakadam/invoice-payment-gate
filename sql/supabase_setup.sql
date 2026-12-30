-- Run in Supabase: SQL Editor -> New query -> paste -> Run. Do this BEFORE deploying the app.
-- Safe to run more than once. It only adds things: no existing row or file is changed or deleted.
-- Uses its own bucket, table and function names, so it can share a project with other apps.

insert into storage.buckets (id, name, public) values ('invoice-pdfs', 'invoice-pdfs', false)
on conflict (id) do nothing;

create table if not exists public.invoice_reviews (
  id         uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now(),
  record_id  text not null,          -- the invoice id
  source     text not null,          -- pdf-embedded | pdf-ai | sample | json
  file_name  text,
  file_path  text,                   -- path inside the invoice-pdfs bucket
  verdict    text not null,          -- approve | reject | hold_for_person
  report     jsonb not null,
  record     jsonb not null
);

-- Private history: which browser a row belongs to (a hash, never the cookie itself) and which file it was.
-- Rows saved before this have no visitor_id. The app never shows them and never deletes them.
alter table public.invoice_reviews add column if not exists visitor_id text;
alter table public.invoice_reviews add column if not exists file_hash text;
create index if not exists invoice_reviews_visitor_idx on public.invoice_reviews (visitor_id, created_at desc);

-- Row level security on with no policies: only the server's service key can read or write.
alter table public.invoice_reviews enable row level security;

-- Rate limit counters.
create table if not exists public.invoice_gate_usage (
  bucket       text        not null,          -- hashed address, or "site"
  window_start timestamptz not null,
  used         integer     not null default 0,
  primary key (bucket, window_start)
);
alter table public.invoice_gate_usage enable row level security;

-- Returns 0 and counts the units, or returns which limit (1, 2, 3) would be passed and counts nothing.
create or replace function public.invoice_gate_take(p_buckets text[], p_windows integer[], p_limits integer[], p_units integer)
returns integer
language plpgsql
set search_path = public
as $$
declare
  i integer;
  start_at timestamptz;
  have integer;
begin
  perform pg_advisory_xact_lock(hashtext('invoice_gate_take'));
  for i in 1 .. array_length(p_buckets, 1) loop
    start_at := to_timestamp(floor(extract(epoch from now()) / p_windows[i]) * p_windows[i]);
    select used into have from public.invoice_gate_usage where bucket = p_buckets[i] and window_start = start_at;
    if coalesce(have, 0) + p_units > p_limits[i] then
      return i;
    end if;
  end loop;
  for i in 1 .. array_length(p_buckets, 1) loop
    start_at := to_timestamp(floor(extract(epoch from now()) / p_windows[i]) * p_windows[i]);
    insert into public.invoice_gate_usage (bucket, window_start, used) values (p_buckets[i], start_at, p_units)
    on conflict (bucket, window_start) do update set used = public.invoice_gate_usage.used + excluded.used;
  end loop;
  delete from public.invoice_gate_usage where window_start < now() - interval '2 days';
  return 0;
end;
$$;

-- Only the server (service key) may call it. Postgres lets everyone run new functions unless this is removed.
revoke all on function public.invoice_gate_take(text[], integer[], integer[], integer) from public, anon, authenticated;
grant execute on function public.invoice_gate_take(text[], integer[], integer[], integer) to service_role;

-- ------------------------------------------------------------------ approval queue and audit log
create table if not exists public.invoice_queue (
  id             uuid primary key default gen_random_uuid(),
  created_at     timestamptz not null default now(),
  visitor_id     text not null,
  review_id      uuid not null,
  invoice_id     text not null,
  invoice_number text not null,
  supplier       text not null,
  total          text not null,
  source         text not null,
  recommendation text not null,        -- reject | hold_for_person
  stop_reason    text,
  concerns       jsonb not null,
  codes          jsonb not null,
  status         text not null default 'pending' check (status in ('pending', 'approved', 'rejected')),
  note           text,
  decided_at     timestamptz
);
create index if not exists invoice_queue_visitor_idx on public.invoice_queue (visitor_id, status, created_at desc);
alter table public.invoice_queue enable row level security;

create table if not exists public.invoice_audit_events (
  id             uuid primary key default gen_random_uuid(),
  created_at     timestamptz not null default now(),
  visitor_id     text not null,
  review_id      uuid not null,
  invoice_id     text not null,
  event          text not null,        -- reviewed | queued | approved | rejected
  recommendation text not null,
  codes          jsonb not null,
  fingerprint    text                  -- hash of the file or record, so one review is logged once
);
create index if not exists invoice_audit_visitor_idx on public.invoice_audit_events (visitor_id, created_at desc);
alter table public.invoice_audit_events enable row level security;

-- An audit log is only ever added to. This stops changes and deletions, including by the server's own key.
create or replace function public.invoice_audit_is_append_only()
returns trigger
language plpgsql
set search_path = public
as $$
begin
  raise exception 'the audit log cannot be changed';
end;
$$;

drop trigger if exists invoice_audit_no_change on public.invoice_audit_events;
create trigger invoice_audit_no_change before update or delete on public.invoice_audit_events
  for each row execute function public.invoice_audit_is_append_only();
