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
    other_user jsonb := next_login || jsonb_build_object('sub', b, 'email', b::text || '@example.invalid',
        'session_id', gen_random_uuid());
    fixture jsonb := '{"version":1,"subject":"wider wheels"}';
    reply jsonb;
    bad jsonb;
begin
    if has_function_privilege('anon', 'public.lumen_session(text,uuid,bigint,jsonb)', 'execute')
       or has_schema_privilege('anon', 'lumen_private', 'usage') then
        raise exception 'Unexpected guest access';
    end if;
    insert into auth.users (id, email, email_confirmed_at, role, aud)
        values (a, first_login ->> 'email', now(), 'authenticated', 'authenticated'),
               (b, other_user ->> 'email', now(), 'authenticated', 'authenticated');

    set local role authenticated;
    foreach bad in array array[first_login - 'session_id', first_login - 'email',
                               first_login || '{"is_anonymous":true}'::jsonb] loop
        perform set_config('request.jwt.claims', bad::text, true);
        begin
            perform public.lumen_session('attach', laptop);
            raise exception 'Incomplete credentials granted access';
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
    reset role;
end;
$$;
rollback;
