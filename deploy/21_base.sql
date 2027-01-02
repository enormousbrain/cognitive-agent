-- This schema belongs in a dedicated project, never in the Studio database.
create schema eb;
revoke all on schema eb from public, anon, authenticated, service_role;
alter default privileges in schema eb revoke execute on functions from public, anon, authenticated, service_role;
create table eb.server_secret (
    singleton boolean primary key default true check (singleton),
    digest text not null check (digest ~ '^[a-f0-9]{64}$')
);
alter table eb.server_secret enable row level security;
revoke all on eb.server_secret from public, anon, authenticated, service_role;
