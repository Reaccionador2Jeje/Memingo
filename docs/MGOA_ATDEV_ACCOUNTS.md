# MGOA Registry + AtDev Accounts

MGOA Registry uses AtDev Accounts as its developer identity provider and authenticated package-publishing service.

## OIDC application

- Provider: `https://atdev-accounts.cristopheriguaran-7.workers.dev`
- Discovery: `/.well-known/openid-configuration`
- Client ID: `mgoa-registry`
- Client type: public browser client
- Redirect URI: `https://reaccionador2jeje.github.io/Memingo/mgoa/`
- Flow: Authorization Code + PKCE (S256)
- Scopes: `openid profile email`

The Worker registers this exact client and redirect URI when the authorization request arrives. The Memingo GitHub Pages origin is included in the AtDev Accounts Worker CORS allowlist.

## Registry API

The public MGOA index is served by:

```text
GET https://atdev-accounts.cristopheriguaran-7.workers.dev/api/mgoa/registry
```

The endpoint merges the curated GitHub Pages catalog with community packages stored in the AtDev Accounts PostgreSQL database. The Memingo CLI uses this endpoint by default. Public browsing and installation do not require an account.

Authenticated endpoints:

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/mgoa/packages/mine` | List packages owned by the signed-in AtDev user |
| `POST` | `/api/mgoa/packages` | Register a package or publish a new version |
| `GET` | `/api/mgoa/packages/{name}/{version}/archive` | Download a public release archive |

The publishing endpoints require an AtDev Accounts access token issued to the `mgoa-registry` client. The Worker validates the JWT signature, issuer, audience, expiry, token use and the `openid profile` scopes before using the immutable AtDev subject ID as the package owner.

## CLI sign-in

The MGOA CLI uses the same public OIDC client and Authorization Code + PKCE (S256) flow as the website, with a loopback callback on `127.0.0.1` and a temporary port:

```bash
mgoa login
mgoa whoami
mgoa logout
```

The CLI opens the system browser. If automatic browser opening is unavailable, use `mgoa login --no-browser` and open the printed URL yourself. After AtDev Accounts authorizes the request, the browser returns to the local callback and the CLI exchanges the code using its PKCE verifier.

The short-lived access token is stored outside the project in `$XDG_CONFIG_HOME/memingo/auth.json` (or `~/.config/memingo/auth.json`) with owner-only file permissions. The CLI does not store account passwords, client secrets, or GitHub tokens. The current MGOA access-token lifetime is one hour; run `mgoa login` again after it expires. `mgoa logout` removes the local session.

The Worker registers the website redirect URI and the CLI's loopback base URI for the public `mgoa-registry` client. Dynamic loopback ports are accepted only for HTTP callbacks on `127.0.0.1/callback`; the CLI also validates OAuth state and PKCE.

## Website sign-in and publishing

The MGOA website:

- Signs in through Authorization Code + PKCE (S256).
- Keeps the short-lived access token in `sessionStorage` for the current tab only.
- Displays the signed-in AtDev identity and the number of packages owned by that account.
- Enables the package-publishing form only while signed in.
- Sends the ZIP archive and package metadata directly to the AtDev Accounts Worker over HTTPS. The browser never receives a GitHub publishing token or database credential.

A package upload contains metadata (`name`, `version`, `description`, `type`, `license`, `homepage`, and `executables`) plus a ZIP archive of up to 8 MiB. Applications and tools must declare at least one executable command. Each command maps to a safe `.mgo` path.

## Ownership and release rules

- The owner is the immutable AtDev user ID from the verified access token, stored as `owner.id` in the public registry.
- Only the owner can publish a new version or update metadata for their community package.
- Official catalog names cannot be claimed by community publishers.
- Existing community package names cannot be taken over by another account.
- A package version is immutable. Publishing an already-used name/version is rejected; publish a new version instead.
- The Worker calculates SHA-256 from the uploaded bytes. The registry publishes the digest and a public archive endpoint.
- The CLI verifies the downloaded archive checksum and checks that the archive's package name, version and declared executable commands match the registry metadata before creating global command wrappers.

The AtDev Accounts Worker creates the `mgoa_packages` and `mgoa_releases` tables automatically in the configured PostgreSQL database.

## Deployment

After pushing changes to `Reaccionador2Jeje/atdev-accounts`, deploy the updated `worker/` project. The existing Hyperdrive binding and GitHub Pages CORS origin are reused; no GitHub publishing token is exposed to the browser.

The Memingo website is served from `site/`; wait for its GitHub Pages deployment before testing the publishing form.

## CLI publishing

After `mgoa login`, publish directly to AtDev Accounts with:

```bash
mgoa publish .
```

The CLI builds the package ZIP, includes manifest metadata and declared executables, and uploads it with the AtDev access token. The API records the signed-in account as owner and enforces the same ownership and immutable-version rules as website publishing. No GitHub token is needed.

The legacy GitHub Pages mirror remains available through `mgoa publish --mirror`; that path still requires `MGOA_PUBLISH_TOKEN` with Contents write permission.
