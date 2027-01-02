-- The only elevated routine lives outside the Data API schema. Its caller
-- must prove possession of a separate server-only random bearer. The browser
-- never receives this credential or selects database operations.
create function eb.dispatch(op text, args jsonb) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    proof text := current_setting('request.headers', true)::jsonb->>'x-eb-service';
begin
    if proof is null or length(proof) <> 64 or not exists (
        select 1 from eb.server_secret where digest = encode(sha256(convert_to(proof, 'UTF8')), 'hex')
    ) then return '{"error":"forbidden","status":403}'; end if;
    case split_part(op,'_',1)
        when 'health' then return '{"ready":true}';
        when 'auth' then return eb.auth(op,args);
        when 'console' then return eb.console(op,args);
        when 'turn' then return eb.turn(op,args);
        when 'key' then return eb.api(op,args);
        when 'billing' then return eb.billing(op,args);
        else return '{"error":"not_found","status":404}';
    end case;
end;
$$;
revoke execute on all functions in schema eb from public, anon, authenticated, service_role;
grant usage on schema eb to anon;
grant execute on function eb.dispatch(text,jsonb) to anon;
create function public.entities_gateway(op text, args jsonb) returns jsonb
language sql security invoker set search_path = '' as $$
    select eb.dispatch(op,args);
$$;
revoke all on function public.entities_gateway(text,jsonb) from public, authenticated, service_role;
grant execute on function public.entities_gateway(text,jsonb) to anon;
notify pgrst, 'reload schema';
