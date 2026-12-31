-- The bracket challenge (docs/assets/js/challenge.js): groups of readers whose saved brackets are scored against each other.
-- Paste all of it into Supabase's SQL editor and run it, after setup.sql. It's safe to run again after a change.
--
-- A reader's one bracket for a tournament (public.brackets) counts in every group they're in. Pages only get at these
-- tables through the functions below, which decide who sees what:
--   * Nobody can read another person's picks before the lock.
--   * After the lock, a bracket that's in a group can't change, and only one last saved before the lock counts. So a reader
--     who joins late can't bring picks made during the games.

-- Who can make and run groups. Add yourself once, by the email address you sign in with:
--   insert into public.hosts select id from auth.users where email = 'you@example.com';
create table if not exists public.hosts (user_id uuid primary key references auth.users (id) on delete cascade);

-- When each bracket locks. The projected field never does, unless you set a time for a practice run:
--   update public.contests set locks_at = now() where season = 2027 and projected;          -- lock it
--   update public.contests set locks_at = 'infinity' where season = 2027 and projected;     -- open it again
create table if not exists public.contests (
  league text not null check (league in ('mens', 'womens')),
  season int not null,
  projected boolean not null,
  locks_at timestamptz not null default 'infinity',
  primary key (league, season, projected)
);
insert into public.contests (league, season, projected, locks_at) values
  ('mens', 2027, false, '2027-03-18 12:00 America/New_York'), ('womens', 2027, false, '2027-03-19 11:00 America/New_York'),
  ('mens', 2027, true, 'infinity'), ('womens', 2027, true, 'infinity')
on conflict do nothing;

-- code: the end of the group's link. Anyone who has it can join.
create table if not exists public.groups (
  id bigint generated always as identity primary key,
  season int not null,
  name text not null,
  code text not null unique default left(replace(gen_random_uuid()::text, '-', ''), 20),
  made_at timestamptz not null default now()
);
create table if not exists public.members (
  id bigint generated always as identity primary key,
  group_id bigint not null references public.groups (id) on delete cascade,
  user_id uuid not null references auth.users (id) on delete cascade,
  name text not null,
  joined_at timestamptz not null default now(),
  unique (group_id, user_id)
);
-- open: the public challenge, which anyone can join and see. hidden: someone the host took out of it, who can't come back.
alter table public.groups add column if not exists open boolean not null default false;
alter table public.members add column if not exists hidden boolean not null default false;
insert into public.groups (season, name, open) select 2027, 'Public challenge', true where not exists (select 1 from public.groups g where g.season = 2027 and g.open);
create unique index if not exists members_name on public.members (group_id, lower(name));
create index if not exists members_user on public.members (user_id);

-- no policies: the functions are the only way in
alter table public.hosts enable row level security;
alter table public.contests enable row level security;
alter table public.groups enable row level security;
alter table public.members enable row level security;
revoke all on public.hosts, public.contests, public.groups, public.members from anon, authenticated;

-- ---------------------------------------------------------------- what the functions share
create or replace function public.challenge_lock(p_league text, p_season int, p_projected boolean) returns timestamptz
language sql stable security definer set search_path = '' as $$
  select coalesce((select c.locks_at from public.contests c where c.league = p_league and c.season = p_season and c.projected = p_projected), 'infinity');
$$;
create or replace function public.challenge_host() returns boolean language sql stable security definer set search_path = '' as $$
  select exists (select 1 from public.hosts h where h.user_id = (select auth.uid()));
$$;
-- A name for a person or a group: one line, 1 to 24 characters, and none of the invisible ones that can pass for another name.
create or replace function public.challenge_name(p_name text) returns text language plpgsql immutable set search_path = '' as $$
declare v text := btrim(regexp_replace(regexp_replace(coalesce(p_name, ''), '[\u0001-\u001f\u007f-\u009f\u00ad\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]', '', 'g'), '\s+', ' ', 'g'));
begin
  if length(v) not between 1 and 24 then raise exception 'name'; end if;
  return v;
end $$;

-- ---------------------------------------------------------------- the lock
create or replace function public.brackets_lock() returns trigger language plpgsql security definer set search_path = '' as $$
begin
  if now() >= public.challenge_lock(new.league, new.season, new.projected)
     and exists (select 1 from public.members m join public.groups g on g.id = m.group_id where m.user_id = new.user_id and g.season = new.season) then
    raise exception 'locked';
  end if;
  return new;
end $$;
create or replace trigger lock before insert or update on public.brackets for each row execute function public.brackets_lock();

-- ---------------------------------------------------------------- for everyone who's signed in
-- The group a link leads to: its name, and its id for someone who's already in it. A reader who hasn't signed in yet can ask too.
create or replace function public.group_named(p_code text) returns jsonb language sql stable security definer set search_path = '' as $$
  select jsonb_build_object('name', g.name, 'id', (select m.group_id from public.members m where m.group_id = g.id and m.user_id = (select auth.uid())))
  from public.groups g where g.code = p_code;
$$;

-- The public challenge, the reader's groups (or every group, for a host), and when this bracket locks.
create or replace function public.my_groups(p_league text, p_season int, p_projected boolean) returns jsonb
language sql stable security definer set search_path = '' as $$
  with x as (select public.challenge_host() as host, public.challenge_lock(p_league, p_season, p_projected) as at)
  select jsonb_build_object('host', x.host, 'locks_at', nullif(x.at, 'infinity'), 'locked', now() >= x.at, 'groups', coalesce((
    select jsonb_agg(jsonb_build_object('id', g.id, 'name', g.name, 'me', m.name, 'open', g.open, 'code', case when x.host or g.open then g.code end) order by g.open, g.id)
    from public.groups g left join public.members m on m.group_id = g.id and m.user_id = (select auth.uid())
    where g.season = p_season and (x.host or g.open or m.id is not null)), '[]'))
  from x;
$$;

-- Everyone in a group. entry: the picks, which are only here before the lock for the reader's own bracket. The real
-- bracket's come as the short code that fillmodel.js saves with them. The public challenge can be long, so before the lock it
-- only lists the reader, and after it only the people with picks. people: how many are in it.
create or replace function public.standings(p_group bigint, p_league text, p_projected boolean) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare v_season int; v_open boolean; v_lock timestamptz; v_host boolean := public.challenge_host();
begin
  select g.season, g.open into v_season, v_open from public.groups g where g.id = p_group
    and (g.open or v_host or exists (select 1 from public.members m where m.group_id = g.id and m.user_id = (select auth.uid())));
  if v_season is null then raise exception 'gone'; end if;
  v_lock := public.challenge_lock(p_league, v_season, p_projected);
  return jsonb_build_object('locked', now() >= v_lock, 'people', (select count(*) from public.members m where m.group_id = p_group and not m.hidden), 'rows', coalesce((
    select jsonb_agg(jsonb_build_object('id', m.id, 'name', m.name, 'me', m.user_id is not distinct from (select auth.uid()),
      'picked', (select count(*) from jsonb_object_keys(case when jsonb_typeof(b.saved -> 'picks') = 'object' then b.saved -> 'picks' else '{}' end)),
      'entry', case when b.saved is null or (now() < v_lock and m.user_id is distinct from (select auth.uid())) then null
        when not p_projected and jsonb_typeof(b.saved -> 'code') = 'string' and length(b.saved ->> 'code') <= 63 then jsonb_build_object('code', b.saved -> 'code', 'total', b.saved -> 'total')
        else jsonb_build_object('picks', b.saved -> 'picks', 'teams', b.saved -> 'teams', 'total', b.saved -> 'total', 'projected', p_projected) end) order by m.id)
    from public.members m left join public.brackets b
      on b.user_id = m.user_id and b.league = p_league and b.season = v_season and b.projected = p_projected and b.updated_at < v_lock
    where m.group_id = p_group and (m.user_id is not distinct from (select auth.uid()) or (not m.hidden and (v_host or not v_open or (now() >= v_lock and b.saved is not null))))), '[]'));
end $$;

create or replace function public.join_group(p_code text, p_name text) returns bigint language plpgsql security definer set search_path = '' as $$
declare v_group bigint;
begin
  if (select auth.uid()) is null then raise exception 'signed out'; end if;
  select g.id into v_group from public.groups g where g.code = p_code;
  if v_group is null then raise exception 'gone'; end if;
  insert into public.members (group_id, user_id, name) values (v_group, (select auth.uid()), public.challenge_name(p_name)) on conflict (group_id, user_id) do nothing;
  return v_group;
exception when unique_violation then raise exception 'taken';
end $$;
create or replace function public.rename_me(p_group bigint, p_name text) returns void language plpgsql security definer set search_path = '' as $$
begin
  update public.members set name = public.challenge_name(p_name) where group_id = p_group and user_id = (select auth.uid());
exception when unique_violation then raise exception 'taken';
end $$;
create or replace function public.leave_group(p_group bigint) returns void language sql security definer set search_path = '' as $$
  delete from public.members where group_id = p_group and user_id = (select auth.uid()) and not hidden;
$$;

-- ---------------------------------------------------------------- for hosts
create or replace function public.make_group(p_season int, p_name text, p_me text) returns bigint language plpgsql security definer set search_path = '' as $$
declare v_group bigint;
begin
  if not public.challenge_host() then raise exception 'host'; end if;
  insert into public.groups (season, name) values (p_season, public.challenge_name(p_name)) returning id into v_group;
  insert into public.members (group_id, user_id, name) values (v_group, (select auth.uid()), public.challenge_name(p_me));
  return v_group;
end $$;
create or replace function public.rename_group(p_group bigint, p_name text) returns void language plpgsql security definer set search_path = '' as $$
begin
  if not public.challenge_host() then raise exception 'host'; end if;
  update public.groups set name = public.challenge_name(p_name) where id = p_group;
end $$;
-- a new link, for when the old one got around. The old one stops working, and everyone who joined stays.
create or replace function public.new_link(p_group bigint) returns void language plpgsql security definer set search_path = '' as $$
begin
  if not public.challenge_host() then raise exception 'host'; end if;
  update public.groups set code = default where id = p_group;
end $$;
create or replace function public.remove_member(p_member bigint) returns void language plpgsql security definer set search_path = '' as $$
begin
  if not public.challenge_host() then raise exception 'host'; end if;
  -- anyone can join the public challenge, so taking someone out of it hides them instead
  update public.members m set hidden = true from public.groups g where m.id = p_member and g.id = m.group_id and g.open;
  if not found then delete from public.members where id = p_member; end if;
end $$;
create or replace function public.delete_group(p_group bigint) returns void language plpgsql security definer set search_path = '' as $$
begin
  if not public.challenge_host() then raise exception 'host'; end if;
  delete from public.groups where id = p_group;
end $$;

-- Supabase lets everyone run a new function, so each one is closed first and then opened to the right people.
revoke all on function public.challenge_lock(text, int, boolean), public.challenge_host(), public.challenge_name(text), public.brackets_lock(),
  public.group_named(text), public.my_groups(text, int, boolean), public.standings(bigint, text, boolean), public.join_group(text, text), public.rename_me(bigint, text),
  public.leave_group(bigint), public.make_group(int, text, text), public.rename_group(bigint, text), public.new_link(bigint), public.remove_member(bigint), public.delete_group(bigint)
  from public, anon, authenticated;
grant execute on function public.group_named(text), public.my_groups(text, int, boolean), public.standings(bigint, text, boolean) to anon, authenticated;   -- without an account, only the public challenge
grant execute on function public.join_group(text, text), public.rename_me(bigint, text),
  public.leave_group(bigint), public.make_group(int, text, text), public.rename_group(bigint, text), public.new_link(bigint), public.remove_member(bigint), public.delete_group(bigint)
  to authenticated;
