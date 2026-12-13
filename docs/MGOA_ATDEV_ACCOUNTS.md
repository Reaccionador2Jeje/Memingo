# MGOA Registry + AtDev Accounts

MGOA Registry uses AtDev Accounts as its developer identity provider.

## OIDC application

- Provider: `https://atdev-accounts.cristopheriguaran-7.workers.dev`
- Discovery: `/.well-known/openid-configuration`
- Client ID: `mgoa-registry`
- Client type: public browser client
- Redirect URI: `https://reaccionador2jeje.github.io/Memingo/mgoa/`
- Flow: Authorization Code + PKCE (S256)
- Scopes: `openid profile email`

The AtDev Accounts Worker registers this exact client and redirect URI when the authorization request arrives. The Memingo GitHub Pages origin is already included in the AtDev Accounts Worker CORS allowlist.

## Current implementation

The MGOA Registry page provides:
- Sign in with AtDev Accounts.
- PKCE verifier and state generation.
- Authorization-code exchange using the public client.
- User profile lookup through the OIDC userinfo endpoint.
- Sign out for the current browser tab.
- Developer identity display and ownership-aware package counting for registry records that contain an `owner.id`.

The browser keeps the short-lived access token in `sessionStorage` only. It is not written to localStorage, project files, or the package registry.

## Deployment

After pushing changes to `Reaccionador2Jeje/atdev-accounts`, deploy the updated `worker/` project so the `mgoa-registry` OAuth client registration is active.

The Memingo website is served from `site/`; its GitHub Pages deployment must finish before testing the new sign-in UI.

## Next phase: authenticated publishing API

The current change establishes developer identity only. It does not yet enable publishing or editing packages from the website.

The next implementation must add a server-side MGOA publishing API that:
1. Validates AtDev Accounts access tokens against the issuer, audience/client ID, expiry and required scopes.
2. Stores the GitHub publishing credential only as a server-side secret; never expose it to browser JavaScript.
3. Creates package releases and updates `site/mgoa/index.json` through GitHub's API.
4. Records the immutable AtDev user ID in each community package's `owner.id`.
5. Allows only the recorded owner (or an authorized MGOA administrator) to publish new versions or update package metadata.
6. Rejects official package-name collisions and immutable version/checksum conflicts.
7. Validates package metadata, archive size and SHA-256 before publication.

Do not enable publishing controls until that server-side API is deployed and configured. Public package browsing and installation remain independent of sign-in.
