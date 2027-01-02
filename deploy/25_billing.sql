-- Apply only to a database created for this hosted deployment. No price is enabled.
create table eb.billing_config (
    singleton boolean primary key default true check (singleton),
    mode text not null check (mode in ('off','test','live')),
    price text check (price ~ '^price_[a-zA-Z0-9]+$'),
    check (mode = 'off' or price is not null)
);
insert into eb.billing_config(mode) values ('off');

create table eb.billing_accounts (
    account uuid references eb.accounts(id) on delete restrict,
    mode text not null check (mode in ('test','live')),
    customer text check (customer ~ '^cus_[a-zA-Z0-9]+$'),
    attempt uuid,
    expires bigint,
    revision bigint not null default 0,
    review boolean not null default false,
    subscribed boolean not null default false,
    price text,
    paid_until timestamptz,
    primary key(account,mode),
    unique(mode,customer)
);
create table eb.billing_receipts (
    mode text not null,
    event text not null check (event ~ '^evt_[a-zA-Z0-9]+$'),
    applied_at timestamptz not null default now(),
    primary key(mode,event)
);
alter table eb.billing_config enable row level security;
alter table eb.billing_accounts enable row level security;
alter table eb.billing_receipts enable row level security;
revoke all on eb.billing_config, eb.billing_accounts, eb.billing_receipts from public, anon, authenticated, service_role;

create or replace function eb.plan(account uuid)
returns text language sql stable security invoker set search_path = '' as $$
    select case when exists (
        select 1 from eb.billing_accounts b join eb.billing_config c
          on b.mode = c.mode and b.price = c.price
        where b.account = $1 and b.subscribed and not b.review and b.paid_until > now()
    ) then 'studio' else 'beta' end
$$;

create function eb.billing(op text, args jsonb)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
    cfg eb.billing_config;
    b eb.billing_accounts;
    uid uuid;
    ready boolean;
    stamp bigint := floor(extract(epoch from now()));
begin
    select * into strict cfg from eb.billing_config for share;
    ready := coalesce(cfg.mode <> 'off' and cfg.mode = args->>'mode' and cfg.price = args->>'price',false);
    if not ready and op <> 'billing_status' then
        return '{"error":"billing_disabled","status":503}'::jsonb;
    end if;

    -- These operations are for the server's signature-verified webhook only.
    if op in ('billing_snapshot','billing_apply') then
        select * into b from eb.billing_accounts
          where mode = cfg.mode and customer = args->>'customer' for update;
        if not found or exists (select 1 from eb.billing_receipts
                                where mode = cfg.mode and event = args->>'event') then
            return '{"skip":true}'::jsonb;
        end if;
        if op = 'billing_snapshot' then
            return jsonb_build_object('revision',b.revision);
        end if;
        -- A different webhook may have committed while Stripe was being queried.
        -- Return a retryable error so we reconcile again from a fresh snapshot.
        if b.revision is distinct from (args->>'revision')::bigint then
            return '{"error":"billing_retry","status":503}'::jsonb;
        end if;
        insert into eb.billing_receipts(mode,event) values (cfg.mode,args->>'event')
            on conflict do nothing;
        if not found then return '{"skip":true}'::jsonb; end if;
        update eb.billing_accounts
           set revision = revision + 1,
               price = cfg.price,
               paid_until = to_timestamp((args->>'paid_until')::double precision),
               subscribed = (args->>'subscribed')::boolean,
               review = review or (args->>'review')::boolean,
               attempt = case when (args->>'subscribed')::boolean then null else attempt end
         where account = b.account and mode = cfg.mode;
        return '{}'::jsonb;
    end if;

    uid := eb.owner(args->>'who');
    if uid is null then return '{"error":"unauthorized","status":401}'::jsonb; end if;
    if op = 'billing_checkout' then
        insert into eb.billing_accounts(account,mode) values (uid,cfg.mode)
          on conflict do nothing;
    end if;
    select * into b from eb.billing_accounts where account = uid and mode = cfg.mode for update;
    if op = 'billing_status' then
        return jsonb_build_object('enabled',ready,'plan',eb.plan(uid),'customer',b.customer,
            'review',coalesce(b.review,false),'portal',b.customer is not null,
            'checkout',not coalesce(b.subscribed or b.review,false));
    end if;
    if b.account is null or b.review or b.subscribed then
        return '{"error":"billing_conflict","status":409}'::jsonb;
    end if;
    if op = 'billing_checkout' then
        if b.attempt is null or b.expires <= stamp then
            update eb.billing_accounts set attempt = gen_random_uuid(), expires = stamp + 3600
              where account = uid and mode = cfg.mode returning * into b;
        end if;
        return jsonb_build_object('customer',b.customer,'account',uid,'attempt',b.attempt,'expires',b.expires);
    elsif op = 'billing_bind' then
        if b.attempt is null or b.attempt::text is distinct from args->>'attempt'
           or (b.customer is not null and b.customer is distinct from args->>'customer') then
            return '{"error":"billing_conflict","status":409}'::jsonb;
        end if;
        update eb.billing_accounts set customer = args->>'customer' where account = uid and mode = cfg.mode;
        return '{}'::jsonb;
    end if;
    return '{"error":"invalid_request","status":400}'::jsonb;
end
$$;

revoke all on function eb.plan(uuid), eb.billing(text,jsonb) from public, anon, authenticated, service_role;
