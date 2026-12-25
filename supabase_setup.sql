-- Run once in Supabase: SQL Editor -> New query -> paste -> Run.
-- Safe to run more than once. Uses its own bucket and table, so it can share a project with the other apps.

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

-- Row level security on with no policies: only the server's service key can read or write.
alter table public.invoice_reviews enable row level security;
