-- Run as project owner after deploy/private_lumen.sql on an isolated test
-- project. Only the two transaction-local synthetic accounts are exercised.
begin;
do $$
declare
    a uuid := gen_random_uuid();
    b uuid := gen_random_uuid();
    laptop uuid := gen_random_uuid();
    phone uuid := gen_random_uuid();
    first_login jsonb := jsonb_build_object('sub', a, 'session_id', gen_random_uuid(),
        'email', a::text || '@example.invalid', 'role', 'authenticated', 'is_anonymous', false);
    next_login jsonb := first_login || jsonb_build_object('session_id', gen_random_uuid());
    expired_login jsonb := first_login || jsonb_build_object('session_id', gen_random_uuid());
    other_user jsonb := next_login || jsonb_build_object('sub', b, 'email', b::text || '@example.invalid',
        'session_id', gen_random_uuid());
    fixture jsonb := '{"version":1,"subject":"wider wheels"}';
    reply jsonb;
    bad jsonb;
    operation text;
begin
    if has_function_privilege('anon', 'public.lumen_session(text,uuid,bigint,jsonb)', 'execute')
       or has_function_privilege('anon', 'lumen_private.live_session()', 'execute')
       or has_function_privilege('service_role', 'lumen_private.live_session()', 'execute')
       or has_schema_privilege('anon', 'lumen_private', 'usage') then
        raise exception 'Unexpected session privileges';
    end if;
    insert into auth.users (id, email, email_confirmed_at, role, aud)
        values (a, first_login ->> 'email', now(), 'authenticated', 'authenticated'),
               (b, other_user ->> 'email', now(), 'authenticated', 'authenticated');
    insert into auth.sessions (id, user_id, created_at, updated_at, not_after)
        values ((first_login ->> 'session_id')::uuid, a, now(), now(), null),
               ((next_login ->> 'session_id')::uuid, a, now(), now(), null),
               ((other_user ->> 'session_id')::uuid, b, now(), now(), null),
               ((expired_login ->> 'session_id')::uuid, a, now() - interval '1 hour', now(), now() - interval '1 second');

    set local role authenticated;
    foreach bad in array array[first_login - 'session_id', first_login - 'email',
                               expired_login, first_login || jsonb_build_object('session_id', gen_random_uuid()),
                               first_login || jsonb_build_object('session_id', other_user ->> 'session_id'),
                               first_login || '{"is_anonymous":true}'::jsonb] loop
        perform set_config('request.jwt.claims', bad::text, true);
        begin
            perform public.lumen_session('attach', laptop);
            raise exception 'Invalid credentials granted access';
        exception when insufficient_privilege then null;
        end;
    end loop;
    perform set_config('request.jwt.claims', first_login::text, true);
    reply := public.lumen_session('attach_listening', laptop);
    if not (reply @> '{"status":"ok","revision":0,"data":null,"allow":true}')
       or (reply ->> 'expires')::bigint - (reply ->> 'now')::bigint is distinct from 75 then
        raise exception 'Invalid first attachment';
    end if;
    foreach bad in array array['[]'::jsonb, 'null'::jsonb,
                               jsonb_build_object('text', repeat('x', 131073))] loop
        begin
            perform public.lumen_session('save', laptop, 0, bad);
            raise exception 'Invalid document accepted';
        exception when invalid_parameter_value then null;
        end;
    end loop;
    reply := public.lumen_session('save', laptop, 0, fixture);
    if not (reply @> '{"status":"ok","revision":1,"allow":false}') or reply -> 'data' is distinct from fixture
       or public.lumen_session('read', laptop, 0) <> '{"status":"stale"}'::jsonb
       or public.lumen_session('save', laptop, 0, fixture) <> '{"status":"stale"}'::jsonb
       or public.lumen_session('attach', phone) <> '{"status":"busy"}'::jsonb then
        raise exception 'Revision or device check failed';
    end if;

    perform set_config('request.jwt.claims', other_user::text, true);
    reply := public.lumen_session('attach', phone);
    if not (reply @> '{"status":"ok","revision":0,"data":null}')
       or exists(select 1 from lumen_private.sessions where owner_id = a) then
        raise exception 'Unexpected cross-account read';
    end if;
    update lumen_private.sessions set memory = null where owner_id = a;
    if found then raise exception 'Unexpected cross-account update'; end if;

    perform set_config('request.jwt.claims', next_login::text, true);
    perform public.lumen_session('leave', laptop);
    if public.lumen_session('attach', laptop) <> '{"status":"busy"}'::jsonb
       or public.lumen_session('read', laptop) <> '{"status":"lost"}'::jsonb then
        raise exception 'A different login was able to reuse the device lease';
    end if;
    -- Simulate the deadline without a real delay.
    update lumen_private.sessions set expires_at = now() - interval '1 second' where owner_id = a;
    perform set_config('request.jwt.claims', first_login::text, true);
    if public.lumen_session('save', laptop, 1, fixture) <> '{"status":"lost"}'::jsonb then
        raise exception 'Expired writer revived the lease';
    end if;
    perform set_config('request.jwt.claims', next_login::text, true);
    reply := public.lumen_session('attach', phone);
    if reply -> 'data' is distinct from fixture or reply ->> 'revision' is distinct from '1' then
        raise exception 'Handoff did not restore the right memory';
    end if;
    reply := public.lumen_session('forget', phone, 1);
    if not (reply @> '{"status":"ok","revision":2,"data":null}')
       or public.lumen_session('save', phone, 1, fixture) <> '{"status":"stale"}'::jsonb then
        raise exception 'Deletion did not invalidate the old revision';
    end if;
    perform public.lumen_session('leave', phone);
    perform set_config('request.jwt.claims', first_login::text, true);
    reply := public.lumen_session('attach', laptop);
    if not (reply @> '{"status":"ok","revision":2,"data":null}') then
        raise exception 'Release or tombstone failed';
    end if;

    -- Replay the same JWT after sign-out while its memory and device lease remain.
    perform public.lumen_session('save', laptop, 2, fixture);
    reset role;
    delete from auth.sessions where id = (first_login ->> 'session_id')::uuid and user_id = a;
    set local role authenticated;
    perform set_config('request.jwt.claims', first_login::text, true);
    foreach operation in array array['attach','attach_listening','read','save','forget','leave'] loop
        begin
            perform public.lumen_session(operation, laptop, 3, case when operation = 'save' then fixture end);
            raise exception 'Signed-out JWT accepted for %', operation;
        exception when insufficient_privilege then null;
        end;
    end loop;
    if exists (select 1 from lumen_private.sessions where owner_id = a) then
        raise exception 'Signed-out JWT read memory through RLS';
    end if;
    update lumen_private.sessions set memory = null where owner_id = a;
    if found then raise exception 'Signed-out JWT updated memory through RLS'; end if;
    perform set_config('request.jwt.claims', next_login::text, true);
    if not exists (select 1 from lumen_private.sessions where owner_id = a and memory = fixture and revision = 3) then
        raise exception 'Independent live login lost access to intact memory';
    end if;
    reset role;
end;
$$;
rollback;
