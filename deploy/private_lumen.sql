-- One-time bootstrap on a dedicated Supabase project. Run as a single transaction.
-- Keep lumen_private out of the exposed schemas. Enable email confirmation in
-- Auth. Standard access tokens carry email, not a trusted confirmation date.
-- The application also checks the Auth user before opening a private session.
begin;

create schema lumen_private;
revoke all on schema lumen_private from public, anon, authenticated, service_role;
grant usage on schema lumen_private to authenticated;

create table lumen_private.sessions (
    owner_id uuid primary key references auth.users(id) on delete cascade,
    revision bigint not null default 0 check (revision between 0 and 9007199254740991),
    memory jsonb check (memory is null or
        (jsonb_typeof(memory) = 'object' and octet_length(memory::text) <= 131072)),
    device_id uuid,
    session_id uuid,
    initiative boolean not null default false,
    attached_at timestamptz,
    expires_at timestamptz,
    check (num_nonnulls(device_id, session_id, attached_at, expires_at) in (0, 4))
);

revoke all on lumen_private.sessions from public, anon, authenticated, service_role;
grant select, insert, update on lumen_private.sessions to authenticated;
alter table lumen_private.sessions enable row level security;

-- Live session enforcement. A signed JWT can outlast its Auth session.
-- Only this private predicate needs to read auth.sessions.
create or replace function lumen_private.live_session() returns boolean
language sql volatile security definer set search_path = ''
as $$
    select exists (
        select 1 from auth.sessions s
        where s.id = nullif(auth.jwt() ->> 'session_id', '')::uuid
          and s.user_id = auth.uid()
          and (s.not_after is null or s.not_after > clock_timestamp())
    );
$$;
revoke all on function lumen_private.live_session() from public, anon, authenticated, service_role;
grant execute on function lumen_private.live_session() to authenticated;

drop policy if exists own_lumen on lumen_private.sessions;
create policy own_lumen on lumen_private.sessions for all to authenticated
    using (owner_id = (select auth.uid())
           and (select auth.jwt() ->> 'is_anonymous') = 'false'
           and nullif(btrim((select auth.jwt() ->> 'email')), '') is not null
           and (select lumen_private.live_session()))
    with check (owner_id = (select auth.uid())
           and (select auth.jwt() ->> 'is_anonymous') = 'false'
           and nullif(btrim((select auth.jwt() ->> 'email')), '') is not null
           and (select lumen_private.live_session()));

create or replace function public.lumen_session(
    p_op text, p_device uuid, p_revision bigint default null, p_data jsonb default null
) returns jsonb
language plpgsql security invoker set search_path = ''
as $$
declare
    uid uuid := auth.uid();
    claims jsonb := auth.jwt();
    sid uuid := nullif(claims ->> 'session_id', '')::uuid;
    item lumen_private.sessions%rowtype;
    instant timestamptz;
    mine boolean;
begin
    if uid is null or sid is null or claims ->> 'is_anonymous' is distinct from 'false'
       or nullif(btrim(claims ->> 'email'), '') is null or not lumen_private.live_session() then
        raise insufficient_privilege using message = 'Verified account required';
    end if;
    if p_device is null or p_op is null or p_op not in ('attach','attach_listening','read','save','forget','leave')
       or (p_op in ('save','forget') and p_revision is null)
       or (p_op = 'save' and (jsonb_typeof(p_data) is distinct from 'object'
                              or octet_length(p_data::text) > 131072))
       or (p_op <> 'save' and p_data is not null) then
        raise invalid_parameter_value using message = 'Invalid private session request';
    end if;

    -- Serialize first attach, renewal, read and write on the same owner row.
    -- Time is sampled after the lock so a queued write cannot revive an old lease.
    if p_op in ('attach','attach_listening') then
        insert into lumen_private.sessions (owner_id) values (uid)
            on conflict (owner_id) do nothing;
    end if;
    select * into item from lumen_private.sessions where owner_id = uid for update;
    -- Sign-out or expiry can occur while waiting for the owner row.
    if not lumen_private.live_session() then
        raise insufficient_privilege using message = 'Verified account required';
    end if;
    instant := clock_timestamp();
    mine := item.device_id is not distinct from p_device
            and item.session_id is not distinct from sid;

    if p_op = 'leave' then
        if mine then
            update lumen_private.sessions set device_id = null, session_id = null, attached_at = null, expires_at = null, initiative = false
                where owner_id = uid;
        end if;
        return jsonb_build_object('status', 'ok');
    end if;
    if p_op in ('attach','attach_listening') then
        if not mine and item.expires_at > instant then
            return jsonb_build_object('status', 'busy');
        end if;
        item.attached_at := instant;
        item.initiative := p_op = 'attach_listening';
    elsif not mine or item.expires_at <= instant then
        return jsonb_build_object('status', 'lost');
    elsif p_revision is not null and p_revision <> item.revision then
        return jsonb_build_object('status', 'stale');
    end if;

    -- Forget preserves the new revision so an earlier writer cannot undo it.
    if p_op in ('save','forget') then
        item.revision := item.revision + 1;
        item.memory := p_data;
        item.initiative := false;
    end if;
    update lumen_private.sessions
        set initiative = item.initiative, device_id = p_device, session_id = sid, attached_at = item.attached_at,
            expires_at = instant + interval '75 seconds',
            revision = item.revision, memory = item.memory
        where owner_id = uid returning * into strict item;
    return jsonb_build_object('status', 'ok', 'revision', item.revision, 'data', item.memory,
        'allow', item.initiative,
        'since', floor(extract(epoch from item.attached_at))::bigint,
        'now', floor(extract(epoch from instant))::bigint,
        'expires', floor(extract(epoch from item.expires_at))::bigint);
end;
$$;

revoke all on function public.lumen_session(text, uuid, bigint, jsonb)
    from public, anon, authenticated, service_role;
grant execute on function public.lumen_session(text, uuid, bigint, jsonb) to authenticated;
notify pgrst, 'reload schema';
commit;
