-- Tenant, relationship and daily admission records. No browser database grants.
create table eb.entities (
    id text primary key check (id ~ '^[0-9a-f]{32}$'),
    owner uuid not null references eb.accounts on delete cascade,
    config jsonb not null, revision int not null default 1, sequence bigint not null default 0,
    created timestamptz not null default now()
);
create index by_developer on eb.entities(owner,created);
create table eb.journals (
    entity text references eb.entities on delete cascade, channel text,
    memory jsonb not null, receipt jsonb not null, primary key(entity,channel)
);
create table eb.attempts (
    entity text references eb.entities on delete cascade, channel text, request_id text,
    fingerprint text not null, started timestamptz not null default now(),
    revision int not null, lease uuid, result jsonb,
    primary key(entity,channel,request_id)
);
create index cleanup on eb.attempts(started);
create table eb.meter (
    bucket text, day date, used int not null default 0, primary key(bucket,day)
);
alter table eb.entities enable row level security;
alter table eb.journals enable row level security;
alter table eb.attempts enable row level security;
alter table eb.meter enable row level security;
revoke all on eb.entities, eb.journals, eb.attempts, eb.meter from public, anon, authenticated, service_role;

-- Later migrations replace these deliberately closed defaults.
create function eb.plan(account uuid) returns text language sql stable set search_path='' as $$ select 'beta'::text $$;
create function eb.inventory(eid text) returns jsonb language sql stable set search_path='' as $$ select '[]'::jsonb $$;
create function eb.authorize(eid text, token text) returns jsonb language sql stable set search_path='' as $$ select null::jsonb $$;

create function eb.used(bucket_id text) returns int language sql stable set search_path='' as $$
    select coalesce((select used from eb.meter where bucket=bucket_id and day=(now() at time zone 'UTC')::date),0);
$$;

create function eb.summary(e eb.entities) returns jsonb language sql stable set search_path='' as $$
    select jsonb_build_object('id',e.id,'revision',e.revision,'config',e.config,'used',eb.used(e.id));
$$;

create function eb.console(op text, args jsonb) returns jsonb language plpgsql set search_path='' as $$
declare
    acct uuid := eb.owner(args->>'who');
    e eb.entities%rowtype;
    journal eb.journals%rowtype;
    total int;
    tier text;
    max_entities int;
    denied constant jsonb := '{"error":"not_found","status":404}';
begin
    if acct is null or acct::text is distinct from args->>'account' then
        return '{"error":"session_changed","status":401}';
    end if;
    perform 1 from eb.accounts where id=acct for update;
    tier := eb.plan(acct);
    max_entities := case when tier='studio' then 10 else 3 end;
    select count(*) into total from eb.entities where owner=acct;
    if op='console_usage' then
        return jsonb_build_object('count',total,'capacity',max_entities,'plan',tier,'used',eb.used(acct::text),
            'limit',case when tier='studio' then 1000 else 100 end);
    elsif op='console_list' then
        return jsonb_build_object('entities', coalesce((select jsonb_agg(eb.summary(t) order by t.created,t.id)
            from eb.entities t where t.owner=acct),'[]'::jsonb));
    elsif op='console_create' then
        if total>=max_entities then return '{"error":"entity_limit","status":429}'; end if;
        insert into eb.entities(id,owner,config) values(replace(gen_random_uuid()::text,'-',''),acct,args->'config')
            returning * into e;
    else
        select * into e from eb.entities where id=args->>'id' and owner=acct for update;
        if not found then return denied; end if;
        if op<>'console_get' and e.revision is distinct from (args->>'revision')::int then
            return '{"error":"refresh_required","status":409}';
        end if;
        case op
            when 'console_get' then null;
            when 'console_save' then
                if e.config->>'name' is distinct from args->'config'->>'name' then
                    return '{"error":"immutable_name","status":409}'; end if;
                update eb.entities set config=args->'config',revision=revision+1 where id=e.id returning * into e;
            when 'console_clear' then
                delete from eb.journals where entity=e.id and channel='playground';
                delete from eb.attempts where entity=e.id and channel='playground';
                update eb.entities set revision=revision+1 where id=e.id returning * into e;
            when 'console_delete' then
                delete from eb.entities where id=e.id;
                return '{"deleted":true}';
            else return denied;
        end case;
    end if;
    select * into journal from eb.journals where entity=e.id and channel='playground';
    return eb.summary(e) || jsonb_build_object('memory',coalesce(journal.memory,
        '{"version":1,"next":1,"entries":[],"quiet":false}'::jsonb),'receipt',journal.receipt,'keys',eb.inventory(e.id));
end;
$$;

-- Lock only the short admission / completion transactions, never model I/O.
-- Even a deleted entity consumes its owner's allowance until midnight UTC.
create function eb.turn(op text,args jsonb) returns jsonb language plpgsql set search_path='' as $$
declare
    eid text := args->>'id';
    acct uuid;
    e eb.entities%rowtype;
    row_data eb.attempts%rowtype;
    ch text;
    rid text := args->>'request_id';
    access_info jsonb;
    answer jsonb;
    today date := (now() at time zone 'UTC')::date;
    denied constant jsonb := '{"error":"unauthorized","status":401}';
    conflict constant jsonb := '{"error":"conflict","status":409}';
    limited constant jsonb := '{"error":"turn_limit","status":429}';
    is_api boolean := args ? 'token';
begin
    if is_api then
        access_info := eb.authorize(eid,args->>'token');
        if access_info is null then return denied; end if;
        select owner into acct from eb.entities where id=eid;
    else
        acct := eb.owner(args->>'who');
        if acct is null or acct::text is distinct from args->>'account' then return denied; end if;
    end if;
    perform 1 from eb.accounts where id=acct and enabled for update;
    if not found then return denied; end if;
    select * into e from eb.entities where id=eid and owner=acct for update;
    if not found then return '{"error":"not_found","status":404}'; end if;
    if is_api then
        access_info := eb.authorize(eid,args->>'token');
        if access_info is null then return denied; end if;
        if access_info->>'scope' is distinct from 'talk' then return '{"error":"forbidden","status":403}'; end if;
        ch := access_info->>'channel';
    else
        if e.revision is distinct from (args->>'revision')::int then return conflict; end if;
        ch := 'playground';
    end if;
    if op='turn_reserve' then
        delete from eb.attempts where started<=now()-interval '24 hours';
        select * into row_data from eb.attempts where entity=eid and channel=ch and request_id=rid;
        if found then
            if row_data.result is null or row_data.fingerprint is distinct from args->>'fingerprint' then
                return conflict; end if;
            return jsonb_build_object('replay',row_data.result);
        end if;
        if exists(select 1 from eb.attempts where entity=eid and channel=ch
                  and lease is not null and started>now()-interval '75 seconds') then return conflict; end if;
        if eb.used(acct::text)>=(case when eb.plan(acct)='studio' then 1000 else 100 end)
           or eb.used(eid)>=(e.config->>'daily_limit')::int
           or (select count(*) from eb.attempts where entity=eid and channel=ch
               and started>now()-interval '1 minute')>=12 then return limited; end if;
        if e.config->>'model'<>'mock' or e.config->>'explore'<>'mock' then
            -- Finite global daily allocation for the invite beta across all accounts.
            insert into eb.meter as m(bucket,day,used) values('provider',today,1)
                on conflict(bucket,day) do update set used=m.used+1 where m.used<100;
            if not found then return '{"error":"provider_daily_limit","status":429}'; end if;
        end if;
        insert into eb.meter as m(bucket,day,used) values(acct::text,today,1),(eid,today,1)
            on conflict(bucket,day) do update set used=m.used+1;
        delete from eb.meter where day<today-31;
        insert into eb.attempts(entity,channel,request_id,fingerprint,revision,lease)
            values(eid,ch,rid,args->>'fingerprint',e.revision,gen_random_uuid()) returning * into row_data;
        return jsonb_build_object('lease',row_data.lease,'config',e.config,
            'now',floor(extract(epoch from now()))::bigint,
            'memory',(select memory from eb.journals where entity=eid and channel=ch));
    end if;
    select * into row_data from eb.attempts where entity=eid and channel=ch and request_id=rid
        and lease=(args->>'lease')::uuid and revision=e.revision and started>now()-interval '75 seconds';
    if not found then return conflict; end if;
    if op='turn_commit' then
        update eb.entities set sequence=sequence+1 where id=eid returning * into e;
        answer := (args->'receipt') || jsonb_build_object('revision',e.sequence);
        insert into eb.journals(entity,channel,memory,receipt) values(eid,ch,args->'memory',answer)
            on conflict(entity,channel) do update set memory=excluded.memory,receipt=excluded.receipt;
    elsif op<>'turn_cancel' then return denied;
    end if;
    update eb.attempts set lease=null,result=answer where entity=eid and channel=ch and request_id=rid;
    return jsonb_build_object('receipt',answer);
end;
$$;
revoke execute on all functions in schema eb from public, anon, authenticated, service_role;
grant execute on function eb.dispatch(text,jsonb) to anon;
