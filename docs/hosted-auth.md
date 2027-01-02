# Join the Entities beta

1. Open [Entities](https://enormousbrain.com/entities) and expand **Have an invitation?**
2. Paste the invitation into the code field. Choose a handle starting with a letter. The handle supports 3–32 lowercase letters, digits, underscores and hyphens.
3. Choose **Create account with a passkey**. Save the passkey in a trusted credential manager and complete the device prompt.
4. On your next visit, use **Sign in with a passkey**. If your manager syncs passkeys, the same passkey can work on another device. Some browsers also support signing in with a nearby phone.

The beta accepts a single discoverable passkey per account. Choose a credential manager you can recover. **Losing the only passkey can leave the account inaccessible.** There is no email reset. A new invitation creates another account and cannot recover an existing workspace. A local developer console profile and a private Studio sign-in remain independent.

## Invitations

The beta owner can choose **Invite a developer**, copy a single-use invitation and send it privately. An invitation expires after 24 hours. The code disappears from the console when the owner leaves the tab or dismisses it. Keep it out of URLs, tickets and source control. Anyone with an unused code can claim it. Up to ten unused developer invitations can be outstanding at once.

If a passkey prompt is cancelled, begin again with the original invitation. A failed challenge does not consume the invitation. If the network drops during registration, try signing in with the newly created passkey before retrying enrollment. A completed enrollment consumes the invitation and some credential managers may retain a key even when enrollment fails.

## Operator setup

Apply the hosted migrations on the dedicated Entities project. The accounts migration expects the private `eb` schema and `pgcrypto` in `extensions`. Keep access to the SQL editor restricted. To initialize the first owner, an operator runs this in that project's SQL editor.

```sql
select eb.invite_owner();
```

Redeem the returned code through **Have an invitation?** on the canonical site. The owner invitation grants invitation privileges, so keep it private. Calling the function again invalidates a prior unused owner code. Once an owner has enrolled, the function refuses further bootstrap requests. Routine invitations come from the console. Neither an ordinary invitation nor a handle such as `admin` grants owner authority.

## Boundaries

- WebAuthn verification requires user verification, user presence, the exact HTTPS origin and the relying party `enormousbrain.com`. Keys created for another site or a deployment preview cannot sign in here. The browser sends credential identifiers, public registration material and signed assertions. Device biometrics stay with the authenticator.
- A ceremony uses a random flow identifier and a separate challenge, expires after five minutes and is consumed before verification. The server stores only digests of flow identifiers, invitations and session tokens. Public keys and credential IDs are stored with the account.
- The server sets an opaque Secure, HttpOnly, SameSite=Strict console cookie scoped to `/entities/console`. Sessions expire after 12 hours. Up to eight sessions are retained per account. Signing out ends the current browser session. Application keys and their separate sessions have their own lifecycle.
- The SQL gateway verifies a server-only secret. Direct table access is denied to client roles. The database limits registration starts and sign-in starts independently to 120 per UTC minute across the beta. This coarse guard can affect other developers during a traffic spike. Use edge controls for client-specific traffic limits.
- The hosted Python build uses `webauthn==2.8.0`. Run `python -m unittest discover -s tests -p test_hosted_auth.py -v` with that dependency to check synthetic registration and authentication without a physical device. A separate hands-on browser check is needed for the platform prompt, passkey sync and device switching.
