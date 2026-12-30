-- The database behind signing in (docs/assets/js/account.js): one row for each bracket a reader has saved.
-- Paste all of it into Supabase's SQL editor and run it. It's safe to run again after a change.

create table if not exists public.brackets (
  user_id uuid not null default auth.uid() references auth.users (id) on delete cascade,
  league text not null check (league in ('mens', 'womens')),
  season int not null,
  projected boolean not null,   -- picks on the projected field get a row of their own, so an old page can't write over real ones
  saved jsonb not null check (jsonb_typeof(saved) = 'object' and octet_length(saved::text) <= 10000),   -- what the browser keeps (fillmodel.js save), about 3 KB
  updated_at timestamptz not null default now(),
  primary key (user_id, league, season, projected)
);

create or replace function public.brackets_touch() returns trigger language plpgsql set search_path = '' as $$
begin
  new.updated_at := now();
  return new;
end $$;
create or replace trigger touch before insert or update on public.brackets for each row execute function public.brackets_touch();

-- Readers can see and change their own rows and nobody else's. Someone who isn't signed in can't see any.
alter table public.brackets enable row level security;
revoke all on public.brackets from anon, authenticated;
grant select, insert, update on public.brackets to authenticated;
drop policy if exists "read your own" on public.brackets;
drop policy if exists "add your own" on public.brackets;
drop policy if exists "change your own" on public.brackets;
create policy "read your own" on public.brackets for select to authenticated using ((select auth.uid()) = user_id);
-- only for this season, so an account can't fill up the database
create policy "add your own" on public.brackets for insert to authenticated
  with check ((select auth.uid()) = user_id and season between extract(year from now()) and extract(year from now()) + 1);
create policy "change your own" on public.brackets for update to authenticated using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id and season between extract(year from now()) and extract(year from now()) + 1);

-- "Delete account" removes the reader's own account, and their brackets go with it.
create or replace function public.delete_account() returns void language sql security definer set search_path = '' as $$
  delete from auth.users where id = (select auth.uid());
$$;
revoke all on function public.delete_account() from public, anon;
grant execute on function public.delete_account() to authenticated;

-- The daily refresh calls this (scripts/keep_awake.sh), because a free project pauses after a week with little use.
create or replace function public.awake() returns boolean language sql stable security definer set search_path = '' as $$
  select count(*) >= 0 from public.brackets;
$$;
revoke all on function public.awake() from public;
grant execute on function public.awake() to anon, authenticated;
