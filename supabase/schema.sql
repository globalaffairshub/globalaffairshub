-- Global Affairs Hub: database for candidate profiles, newsletter, waitlist and job requests.
-- Paste this whole file into Supabase > SQL Editor > New query, and run it once.
-- Then put your project URL and anon key into CONFIG at the top of the script in site/index.html.

-- ------------------------------------------------------------------ candidate profiles
create table if not exists public.profiles (
  id          uuid primary key references auth.users(id) on delete cascade,  -- one profile per signed-in person
  name        text not null check (char_length(name) between 1 and 80),
  email       text not null check (char_length(email) <= 120),
  headline    text check (char_length(headline) <= 120),
  city        text check (char_length(city) <= 60),
  country     text check (char_length(country) <= 60),
  years       int  check (years between 0 and 50),
  languages   text[] default '{}',
  sectors     text[] default '{}',
  regions     text[] default '{}',
  contracts   text[] default '{}',
  cv          text check (cv is null or cv = '' or cv like 'https://%'),
  summary     text check (char_length(summary) <= 600),
  consent     boolean not null default false check (consent),               -- must agree to be listed
  updated_at  timestamptz not null default now()
);

-- paying recruiters: add a row here (Table editor) when a Recruiter plan is paid; set active=false when it ends
create table if not exists public.recruiters (
  user_id    uuid primary key references auth.users(id) on delete cascade,
  company    text,
  active     boolean not null default true,
  paid_until date
);

create or replace function public.is_recruiter() returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.recruiters r
                 where r.user_id = auth.uid() and r.active and (r.paid_until is null or r.paid_until >= current_date));
$$;

alter table public.profiles enable row level security;
alter table public.recruiters enable row level security;

-- each person manages only their own profile
create policy "own profile: read"   on public.profiles for select using (auth.uid() = id);
create policy "own profile: insert" on public.profiles for insert with check (auth.uid() = id);
create policy "own profile: update" on public.profiles for update using (auth.uid() = id) with check (auth.uid() = id);
create policy "own profile: delete" on public.profiles for delete using (auth.uid() = id);
-- paying recruiters see full profiles, including email and CV link
create policy "recruiters: read all" on public.profiles for select using (public.is_recruiter());
-- recruiters can check their own status
create policy "recruiter: own row" on public.recruiters for select using (auth.uid() = user_id);

-- everyone (also signed-out visitors) sees profiles WITHOUT email and CV link
create or replace view public.public_profiles as
  select id, name, headline, city, country, years, languages, sectors, regions, contracts, summary, updated_at
  from public.profiles where consent;
grant select on public.public_profiles to anon, authenticated;

-- ------------------------------------------------------------------ newsletter, waitlist, job requests
-- visitors may only ADD rows; only you (in the Supabase dashboard) can read them
create table if not exists public.subscribers (
  id bigint generated always as identity primary key,
  email text not null check (email ~* '^[^@\s]+@[^@\s]+\.[^@\s]+$' and char_length(email) <= 120),
  language text, interests text, created_at timestamptz not null default now()
);
create unique index if not exists subscribers_email on public.subscribers (lower(email));

create table if not exists public.waitlist (
  id bigint generated always as identity primary key,
  name text check (char_length(name) <= 80), email text not null check (char_length(email) <= 120),
  interest text check (char_length(interest) <= 200), city text, field text,
  created_at timestamptz not null default now()
);

create table if not exists public.job_requests (
  id bigint generated always as identity primary key,
  plan text, organisation text, title text, location text, contract text, closing date,
  url text, email text not null, created_at timestamptz not null default now(),
  status text not null default 'new'   -- new / approved / published / rejected
);

alter table public.subscribers  enable row level security;
alter table public.waitlist     enable row level security;
alter table public.job_requests enable row level security;
create policy "anyone can subscribe"      on public.subscribers  for insert to anon, authenticated with check (true);
create policy "anyone can join waitlist"  on public.waitlist     for insert to anon, authenticated with check (true);
create policy "anyone can submit a job"   on public.job_requests for insert to anon, authenticated with check (true);

-- ------------------------------------------------------------------ mentors
-- Members tick "I'd like to mentor" on their profile; you approve them by setting mentor_approved = true.
alter table public.profiles add column if not exists mentor boolean not null default false;
alter table public.profiles add column if not exists mentor_topics text[] default '{}';
alter table public.profiles add column if not exists mentor_approved boolean not null default false;

-- a member cannot approve themselves: keep mentor_approved as it was on their own updates
create or replace function public.keep_mentor_approval() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  if coalesce(auth.role(), '') in ('anon', 'authenticated') then
    new.mentor_approved := coalesce(old.mentor_approved, false) and new.mentor;
  end if;
  return new;
end $$;
drop trigger if exists keep_mentor_approval on public.profiles;
create trigger keep_mentor_approval before insert or update on public.profiles
  for each row execute function public.keep_mentor_approval();

-- approved mentors, visible to everyone (no email or CV)
create or replace view public.mentors as
  select id, name, headline, city, country, years, languages, sectors, mentor_topics, summary
  from public.profiles where consent and mentor and mentor_approved;
grant select on public.mentors to anon, authenticated;

-- mentoring requests: signed-in members ask a mentor; the mentor and the requester can read them
create table if not exists public.mentor_requests (
  id bigint generated always as identity primary key,
  mentor_id uuid not null references public.profiles(id) on delete cascade,
  requester_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  requester_name text, requester_email text, message text check (char_length(message) <= 1000),
  status text not null default 'new', created_at timestamptz not null default now()
);
alter table public.mentor_requests enable row level security;
create policy "member can ask a mentor" on public.mentor_requests for insert to authenticated
  with check (requester_id = auth.uid() and exists (select 1 from public.mentors m where m.id = mentor_id));
create policy "mentor and requester can read" on public.mentor_requests for select
  using (auth.uid() in (mentor_id, requester_id));
create policy "mentor can update status" on public.mentor_requests for update
  using (auth.uid() = mentor_id) with check (auth.uid() = mentor_id);

-- recreate the public view so it does not expose the mentor flags' approval logic
create or replace view public.public_profiles as
  select id, name, headline, city, country, years, languages, sectors, regions, contracts, summary, updated_at, mentor and mentor_approved as is_mentor
  from public.profiles where consent;
grant select on public.public_profiles to anon, authenticated;

-- ------------------------------------------------------------------ CV uploads (PDF)
-- Files live in a private storage bucket "cvs", one folder per person: cvs/<user id>/cv.pdf
alter table public.profiles add column if not exists cv_file text;   -- storage path, e.g. "<user id>/cv.pdf"

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('cvs', 'cvs', false, 5242880, array['application/pdf'])          -- private, max 5 MB, PDF only
on conflict (id) do nothing;

-- the candidate can upload, replace, read and delete only their own CV
create policy "cv: own upload"  on storage.objects for insert to authenticated
  with check (bucket_id = 'cvs' and (storage.foldername(name))[1] = auth.uid()::text);
create policy "cv: own update"  on storage.objects for update to authenticated
  using (bucket_id = 'cvs' and (storage.foldername(name))[1] = auth.uid()::text);
create policy "cv: own read"    on storage.objects for select to authenticated
  using (bucket_id = 'cvs' and (storage.foldername(name))[1] = auth.uid()::text);
create policy "cv: own delete"  on storage.objects for delete to authenticated
  using (bucket_id = 'cvs' and (storage.foldername(name))[1] = auth.uid()::text);
-- paying recruiters can read every CV
create policy "cv: recruiters read" on storage.objects for select to authenticated
  using (bucket_id = 'cvs' and public.is_recruiter());

-- ------------------------------------------------------------------ saved jobs (per account)
create table if not exists public.saved_jobs (
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  url text not null check (url like 'http%' and char_length(url) <= 1000),
  created_at timestamptz not null default now(),
  primary key (user_id, url)
);
alter table public.saved_jobs enable row level security;
create policy "own saved jobs" on public.saved_jobs for all to authenticated
  using (user_id = auth.uid()) with check (user_id = auth.uid());
