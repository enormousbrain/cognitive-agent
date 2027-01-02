-- Apply on the isolated Entities project. The eb schema is private.
-- All application calls come from the authenticated server gateway.
create table eb.accounts (
    id uuid primary key,
    name text not null unique check (name ~ '^[a-z][a-z0-9_-]{2,31}$'),
    admin boolean not null default false,
    enabled boolean not null default true,
    credential text not null unique check (length(credential) between 1 and 1400),
    public_key text not null check (length(public_key) between 1 and 8192),
    sign_count bigint not null check (sign_count between 0 and 4294967295),
    created_at timestamptz not null default now()
);
create unique index one_beta_owner on eb.accounts(admin) where admin;

create table eb.invites (
    digest text primary key,
    issuer uuid references eb.accounts(id) on delete cascade,
    expires timestamptz not null default now() + interval '24 hours'
);
create table eb.account_sessions (
    digest text primary key,
    account uuid not null references eb.accounts(id) on delete cascade,
    expires timestamptz not null default now() + interval '12 hours'
);
create index account_sessions_by_owner on eb.account_sessions(account, expires desc);
create table eb.auth_flows (
    digest text primary key,
    challenge text not null,
    invitation text,
    name text,
    account uuid,
    expires timestamptz not null default now() + interval '5 minutes',
    check ((invitation is null) = (name is null) and (name is null) = (account is null))
);
create table eb.auth_limits (kind text primary key, minute timestamptz not null, starts integer not null);

alter table eb.accounts enable row level security;
alter table eb.invites enable row level security;
alter table eb.account_sessions enable row level security;
alter table eb.auth_flows enable row level security;
alter table eb.auth_limits enable row level security;
revoke all on eb.accounts, eb.invites, eb.account_sessions, eb.auth_flows, eb.auth_limits
    from public, anon, authenticated, service_role;

-- Only the database operator may initialize the very first account.
create function eb.invite_owner() returns text
language plpgsql security invoker set search_path = '' as $$
declare
    token text;
begin
    perform pg_advisory_xact_lock(hashtextextended('eb.bootstrap', 0));
    if exists (select 1 from eb.accounts where admin) then
        raise exception 'Owner is already enrolled';
    end if;
    delete from eb.invites where issuer is null;
    token := 'ebi_' || translate(rtrim(encode(extensions.gen_random_bytes(32), 'base64'), '='), '+/', '-_');
    insert into eb.invites(digest) values (encode(sha256(convert_to(token, 'UTF8')), 'hex'));
    return token;
end;
$$;

create function eb.owner(who text) returns uuid
language sql stable security invoker set search_path = '' as $$
    select a.id from eb.account_sessions s join eb.accounts a on s.account = a.id
    where s.digest = who and s.expires > now() and a.enabled;
$$;

create function eb.auth(op text, args jsonb) returns jsonb
language plpgsql security invoker set search_path = '' as $$
declare
    acct eb.accounts%rowtype;
    flow eb.auth_flows%rowtype;
    ticket eb.invites%rowtype;
    subject uuid;
    reason text;
    starts_this_minute integer;
    denied constant jsonb := '{"error":"sign_in_failed","status":401}';
    limited constant jsonb := '{"error":"slow_down","status":429}';
begin
    if op = 'auth_signout' then
        delete from eb.account_sessions where digest = args->>'who';
        return '{"user":null}';
    elsif op = 'auth_session' then
        select * into acct from eb.accounts where id = eb.owner(args->>'who');
        if not found then return '{"user":null}'; end if;
    elsif op = 'auth_invite' then
        select id into subject from eb.accounts
            where id = eb.owner(args->>'who') and admin and enabled for update;
        if not found then return '{"error":"forbidden","status":403}'; end if;
        delete from eb.invites where expires <= now();
        if (select count(*) from eb.invites where issuer = subject) >= 10 then return limited; end if;
        insert into eb.invites(digest, issuer) values (args->>'invitation', subject);
        return '{}';
    elsif op = 'auth_begin' then
        -- Bounded server-wide guard, in addition to edge rate limiting.
        reason := case when args ? 'invitation' then 'register' else 'login' end;
        insert into eb.auth_limits as l (kind, minute, starts)
            values (reason, date_trunc('minute', now()), 1)
            on conflict (kind) do update set minute = excluded.minute,
            starts = case when l.minute = excluded.minute then l.starts + 1 else 1 end
            returning starts into starts_this_minute;
        if starts_this_minute > 120 then return limited; end if;
        delete from eb.auth_flows where expires <= now();
        if reason = 'register' then
            if not exists (select 1 from eb.invites where digest = args->>'invitation' and expires > now())
                then return '{"error":"invalid_invite","status":403}'; end if;
            if exists (select 1 from eb.accounts where name = args->>'name')
                then return '{"error":"handle_taken","status":409}'; end if;
        end if;
        insert into eb.auth_flows(digest, challenge, invitation, name, account)
            values (args->>'flow', args->>'challenge', args->>'invitation',
                    args->>'name', (args->>'id')::uuid);
        return '{}';
    elsif op = 'auth_take' then
        -- Consume the challenge even when verification later fails.
        delete from eb.auth_flows where digest = args->>'flow' and expires > now()
            returning * into flow;
        if not found then return denied; end if;
        if flow.invitation is not null then
            return jsonb_build_object('challenge', flow.challenge, 'invitation', flow.invitation,
                                      'name', flow.name, 'id', flow.account);
        end if;
        select * into acct from eb.accounts where credential = args->>'credential' and enabled;
        if not found then return denied; end if;
        return jsonb_build_object('challenge', flow.challenge, 'id', acct.id,
                                  'public_key', acct.public_key, 'sign_count', acct.sign_count);
    elsif op in ('auth_register', 'auth_login') then
        if op = 'auth_register' then
            perform pg_advisory_xact_lock(hashtextextended('eb.bootstrap', 0));
            delete from eb.invites where digest = args->>'invitation' and expires > now()
                returning * into ticket;
            if not found then return denied; end if;
            if ticket.issuer is not null and not exists (
                select 1 from eb.accounts where id = ticket.issuer and admin and enabled
            ) then return denied; end if;
            insert into eb.accounts(id, name, admin, credential, public_key, sign_count)
                values ((args->>'id')::uuid, args->>'name', ticket.issuer is null,
                        args->>'credential', args->>'public_key', (args->>'sign_count')::bigint)
                returning * into acct;
        else
            update eb.accounts set sign_count = (args->>'sign_count')::bigint
                where id = (args->>'id')::uuid and credential = args->>'credential'
                and enabled and sign_count = (args->>'previous_count')::bigint
                and (sign_count < (args->>'sign_count')::bigint or
                     (sign_count = 0 and args->>'sign_count' = '0'))
                returning * into acct;
            if not found then return denied; end if;
        end if;
        delete from eb.account_sessions where expires <= now() or digest = args->>'previous';
        delete from eb.account_sessions where digest in (
            select digest from eb.account_sessions where account = acct.id
            order by expires desc offset 7
        );
        insert into eb.account_sessions(digest, account) values (args->>'session', acct.id);
    else
        return '{"error":"invalid_action","status":400}';
    end if;
    return jsonb_build_object('user', jsonb_build_object('id', acct.id, 'name', acct.name, 'admin', acct.admin));
exception when unique_violation then
    -- Roll back invitation consumption if a handle or credential raced.
    return '{"error":"enrollment_conflict","status":409}';
end;
$$;
revoke all on function eb.owner(text), eb.auth(text,jsonb), eb.invite_owner()
    from public, anon, authenticated, service_role;
