create table if not exists users(id uuid primary key default gen_random_uuid(), username text unique not null, pass text not null);
create table if not exists sessions(token text primary key, user_id uuid references users on delete cascade, expires timestamptz default now()+interval '30 days');
create table if not exists chats(id uuid primary key default gen_random_uuid(), kind text not null, title text, pair text unique, created_at timestamptz default now());
create table if not exists members(chat_id uuid references chats on delete cascade, user_id uuid references users on delete cascade, role text not null default 'member', primary key(chat_id,user_id));
create table if not exists messages(id uuid primary key default gen_random_uuid(), chat_id uuid not null references chats on delete cascade, sender uuid not null references users,
 body text not null check(length(body) between 1 and 4000), reply_to uuid references messages on delete set null, file_id uuid, file_name text,
 created_at timestamptz default now(), edited_at timestamptz);
create index if not exists messages_chat on messages(chat_id,created_at);
alter table users add column if not exists seen timestamptz;
alter table members add column if not exists read_at timestamptz not null default now();
alter table messages add column if not exists reactions jsonb not null default '{}', add column if not exists forwarded text;
alter table users add column if not exists display text, add column if not exists bio text, add column if not exists avatar text, add column if not exists hide boolean not null default false;
alter table chats add column if not exists about text, add column if not exists avatar text, add column if not exists public boolean not null default false, add column if not exists link text unique;
alter table chats add column if not exists pinned uuid references messages on delete set null;
create table if not exists hidden(user_id uuid references users on delete cascade, message_id uuid references messages on delete cascade, primary key(user_id,message_id));
alter table messages add column if not exists album uuid, add column if not exists size int, add column if not exists duration int;
alter table chats add column if not exists locked boolean not null default false;
alter table members add column if not exists muted boolean not null default false;
create table if not exists bans(chat_id uuid references chats on delete cascade, user_id uuid references users on delete cascade, primary key(chat_id,user_id));
create table if not exists photos(id uuid primary key default gen_random_uuid(), owner uuid not null, data text not null, created_at timestamptz default now());
insert into photos(owner,data) select id,avatar from (select id,avatar from users union all select id,avatar from chats) x where avatar is not null and not exists(select 1 from photos where owner=x.id);
alter table members add column if not exists archived boolean not null default false, add column if not exists closed boolean not null default false, add column if not exists gone timestamptz not null default '-infinity';
alter table sessions add column if not exists id uuid not null default gen_random_uuid(), add column if not exists ua text, add column if not exists ip text,
 add column if not exists created timestamptz not null default now(), add column if not exists active timestamptz not null default now();
alter table members add column if not exists denied text[] not null default '{}';
create table if not exists audit(id bigserial primary key, chat_id uuid references chats on delete cascade, actor uuid references users, action text not null, target uuid, at timestamptz default now());
create index if not exists audit_chat on audit(chat_id,at);
alter table messages alter column size type bigint;
create table if not exists files(id uuid primary key default gen_random_uuid(), owner uuid not null references users on delete cascade,
 size bigint not null check(size between 0 and 2147483648), name text not null, done boolean not null default false, attached boolean not null default false, touched timestamptz not null default now());
create index if not exists files_owner on files(owner);
create index if not exists messages_file on messages(file_id);
insert into files(id,owner,size,name,done,attached) select distinct on(file_id) file_id,sender,coalesce(size,0),coalesce(file_name,'file'),true,true from messages m
 where file_id is not null and not exists(select 1 from files where id=m.file_id) order by file_id,(forwarded is not null),created_at;
create or replace function check_quota() returns trigger language plpgsql as $$
begin
 perform pg_advisory_xact_lock(hashtext(new.owner::text));
 if (select coalesce(sum(size),0) from files where owner=new.owner)+new.size > 5368709120 then raise exception 'quota'; end if;
 return new;
end $$;
drop trigger if exists quota on files;
create trigger quota before insert on files for each row execute function check_quota();
alter table users add column if not exists bot boolean not null default false;
alter table users add column if not exists verified boolean not null default false;
create table if not exists user_bans(user_id uuid primary key references users on delete cascade, banned_by uuid references users, banned_at timestamptz not null default now());
create table if not exists welcomed(user_id uuid primary key references users on delete cascade, at timestamptz default now());
alter table messages add column if not exists buttons jsonb;
create table if not exists bot_state(user_id uuid primary key references users on delete cascade, state text not null);
create table if not exists support(message_id uuid primary key references messages on delete cascade, user_id uuid not null references users on delete cascade);
create table if not exists blocks(user_id uuid references users on delete cascade, blocked uuid references users on delete cascade, primary key(user_id,blocked));
create table if not exists saved_gifs(owner uuid not null references users on delete cascade, file_id uuid not null references files on delete cascade, file_name text not null, created_at timestamptz not null default now(), primary key(owner,file_id));

-- Durable GIF bytes live in PostgreSQL, not the ephemeral app filesystem.
create table if not exists file_blobs(file_id uuid primary key references files(id) on delete cascade, data bytea not null, sha256 text not null, created_at timestamptz not null default now());
create index if not exists file_blobs_created on file_blobs(created_at);

create table if not exists push_subscriptions(
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references users on delete cascade,
  endpoint text not null unique,
  p256dh text not null,
  auth text not null,
  created_at timestamptz not null default now()
);
create index if not exists push_subscriptions_user on push_subscriptions(user_id);


alter table users add column if not exists custom_status text;
alter table users add column if not exists banner text;
alter table users add column if not exists birthday date;
alter table users add column if not exists presence_mode text not null default 'online';
alter table messages add column if not exists client_nonce uuid;
create unique index if not exists messages_sender_client_nonce
  on messages(sender,client_nonce) where client_nonce is not null;
create index if not exists members_user_chat on members(user_id,chat_id);
create index if not exists sessions_user_expires on sessions(user_id,expires);
create index if not exists blocks_blocked_user on blocks(blocked,user_id);
create index if not exists hidden_user_message on hidden(user_id,message_id);
create index if not exists messages_chat_created_desc on messages(chat_id,created_at desc);


-- A user contributes at most one view to each channel message.
create table if not exists message_views(
  message_id uuid not null references messages on delete cascade,
  user_id uuid not null references users on delete cascade,
  viewed_at timestamptz not null default now(),
  primary key(message_id,user_id)
);
create index if not exists message_views_message on message_views(message_id);


-- A stable per-user accent color, shared across every group.
alter table users add column if not exists name_color text not null default (array['#8b5cf6','#2563eb','#dc2626','#059669','#d97706','#db2777','#0891b2','#65a30d'])[floor(random()*8)::int+1];

alter table members add column if not exists custom_title text;
