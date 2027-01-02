-- An integration grant is stable. Replacing credentials never renames its
-- relationship channels. All tables are behind the existing server gateway.
create table eb.api_grants (
    id text primary key check (id ~ '^[a-f0-9]{32}$'),
    entity text not null references eb.entities(id) on delete cascade,
    label text not null check (length(label) between 1 and 40),
    scope text not null check (scope in ('read','talk')),
    created_at timestamptz not null default now()
);
create index api_grants_entity on eb.api_grants(entity, created_at);

create table eb.api_subjects (
    grant_id text not null references eb.api_grants(id) on delete cascade,
    subject text not null check (subject ~ '^[a-f0-9]{64}$'),
    primary key (grant_id, subject)
);

-- A root credential has no expiry. A child expires after five minutes.
-- A null subject selects the grant's default conversation in either case.
create table eb.api_tokens (
    digest text primary key check (digest ~ '^[a-f0-9]{64}$'),
    grant_id text not null references eb.api_grants(id) on delete cascade,
    subject text,
    expires timestamptz,
    check (expires is not null or subject is null),
    foreign key (grant_id, subject) references eb.api_subjects(grant_id, subject) on delete cascade
);
create unique index one_root_per_grant on eb.api_tokens(grant_id) where expires is null;
create index api_token_expiry on eb.api_tokens(grant_id, expires);

alter table eb.api_grants enable row level security;
alter table eb.api_subjects enable row level security;
alter table eb.api_tokens enable row level security;
revoke all on eb.api_grants, eb.api_subjects, eb.api_tokens
    from public, anon, authenticated, service_role;

create or replace function eb.authorize(eid text, token text) returns jsonb
language sql volatile security invoker set search_path = '' as $$
    select jsonb_build_object('channel', g.id || '.' || coalesce(t.subject, 'default'),
                              'scope', g.scope, 'grant_id', g.id)
    from eb.api_tokens t join eb.api_grants g on g.id = t.grant_id
    join eb.entities e on e.id = g.entity join eb.accounts a on a.id = e.owner
    where t.digest = token and e.id = eid and a.enabled
        and (t.expires is null or t.expires > clock_timestamp());
$$;

create or replace function eb.inventory(eid text) returns jsonb
language sql stable security invoker set search_path = '' as $$
    select coalesce(jsonb_agg(jsonb_build_object(
        'id', g.id, 'label', g.label, 'scope', g.scope,
        'used', (select count(*) from eb.attempts a
                 where a.entity = eid and a.started > now() - interval '24 hours' and left(a.channel, 33) = g.id || '.'),
        'revoked', not exists (select 1 from eb.api_tokens t
                               where t.grant_id = g.id and t.expires is null)
    ) order by g.created_at, g.id), '[]'::jsonb)
    from eb.api_grants g where g.entity = eid;
$$;

create function eb.api(op text, args jsonb) returns jsonb
language plpgsql security invoker set search_path = '' as $$
declare
    eid text := args->>'id';
    gid text := args->>'key_id';
    subject_hash text := args->>'subject';
    owner_id uuid;
    profile eb.entities%rowtype;
    authz jsonb;
    root_key boolean;
    capabilities jsonb;
    deadline timestamptz;
    denied constant jsonb := '{"error":"unauthorized","status":401}';
    missing constant jsonb := '{"error":"not_found","status":404}';
    invalid constant jsonb := '{"error":"invalid_request","status":400}';
    ok constant jsonb := '{"ok":true}';
begin
    if op in ('key_describe','key_session') then
        -- A credential selects one entity for MCP. All other routes supply
        -- an explicit ID, checked against the same credential here.
        if op = 'key_describe' and not (args ? 'id') then
            select g.entity into eid from eb.api_grants g
                join eb.api_tokens t on t.grant_id = g.id where t.digest = args->>'token';
        end if;
        if op = 'key_session' then
            -- Follow the owner -> entity lock order used by control and turn
            -- writes. Recheck the grant after waiting for any rotation.
            select a.id into owner_id from eb.accounts a join eb.entities e on e.owner = a.id
                join eb.api_grants g on g.entity = e.id join eb.api_tokens t on t.grant_id = g.id
                where a.enabled and e.id = eid and t.digest = args->>'token' for update of a;
            if not found then return denied; end if;
            select * into profile from eb.entities where id = eid and owner = owner_id for update;
        else
            select * into profile from eb.entities where id = eid;
        end if;
        if not found then return denied; end if;
        authz := eb.authorize(eid, args->>'token');
        if authz is null then return denied; end if;
        gid := authz->>'grant_id';
        select exists (select 1 from eb.api_tokens t where t.digest = args->>'token'
            and t.grant_id = gid and t.expires is null) into root_key;
        if op = 'key_describe' then
            capabilities := '["read"]';
            if authz->>'scope' = 'talk' then capabilities := capabilities || '["talk"]'::jsonb; end if;
            if root_key then capabilities := capabilities || '["session"]'::jsonb; end if;
            return jsonb_build_object('id', eid, 'revision', profile.revision,
                'name', profile.config->>'name', 'model', profile.config->>'model',
                'voice', profile.config->>'voice', 'input', profile.config->>'input',
                'capabilities', capabilities);
        end if;
        if not root_key then return '{"error":"forbidden","status":403}'; end if;
        if coalesce(args->>'session','') !~ '^[a-f0-9]{64}$'
           or (args ? 'subject' and coalesce(subject_hash,'') !~ '^[a-f0-9]{64}$')
            then return invalid; end if;
        delete from eb.api_tokens where grant_id = gid and expires <= clock_timestamp();
        if (select count(*) from eb.api_tokens where grant_id = gid and expires is not null) >= 8
            then return '{"error":"session_limit","status":429}'; end if;
        if subject_hash is not null and not exists (
            select 1 from eb.api_subjects s where s.grant_id = gid and s.subject = subject_hash
        ) then
            if (select count(*) from eb.api_subjects where grant_id = gid) >= 100
                then return '{"error":"subject_limit","status":429}'; end if;
            insert into eb.api_subjects(grant_id,subject) values (gid,subject_hash);
        end if;
        deadline := date_trunc('second', clock_timestamp()) + interval '300 seconds';
        insert into eb.api_tokens(digest,grant_id,subject,expires)
            values (args->>'session',gid,subject_hash,deadline);
        return jsonb_build_object('expires_at',extract(epoch from deadline)::bigint);
    end if;

    if op not in ('key_issue','key_rotate','key_revoke','key_forget') then return invalid; end if;
    select a.id into owner_id from eb.accounts a where a.id = eb.owner(args->>'who')
        and a.id::text = args->>'account' and a.enabled for update;
    if not found then return denied; end if;
    select * into profile from eb.entities where id = eid and owner = owner_id for update;
    if not found then return missing; end if;
    if profile.revision::text is distinct from args->>'revision'
        then return '{"error":"refresh_required","status":409}'; end if;
    if coalesce(gid,'') !~ '^[a-f0-9]{32}$' then return invalid; end if;
    if op in ('key_issue','key_rotate') and coalesce(args->>'digest','') !~ '^[a-f0-9]{64}$'
        then return invalid; end if;

    if op = 'key_issue' then
        if (select count(*) from eb.api_grants where entity = eid) >= 16
            then return '{"error":"key_limit","status":429}'; end if;
        if coalesce(args->>'scope','') not in ('read','talk')
           or length(trim(coalesce(args->>'label',''))) not between 1 and 40 then return invalid; end if;
        insert into eb.api_grants(id,entity,label,scope) values (gid,eid,args->>'label',args->>'scope');
    else
        if not exists (select 1 from eb.api_grants where id = gid and entity = eid)
            then return missing; end if;
        if op = 'key_forget' then
            delete from eb.attempts where entity = eid and left(channel,33) = gid || '.';
            delete from eb.journals where entity = eid and left(channel,33) = gid || '.';
            delete from eb.api_grants where id = gid and entity = eid;
            return ok;
        end if;
        -- Revoke and rotate both remove every child session atomically.
        delete from eb.api_tokens where grant_id = gid;
        if op = 'key_revoke' then return ok; end if;
    end if;
    insert into eb.api_tokens(digest,grant_id) values (args->>'digest',gid);
    return ok;
end;
$$;
revoke all on function eb.api(text,jsonb), eb.authorize(text,text), eb.inventory(text)
    from public, anon, authenticated, service_role;
