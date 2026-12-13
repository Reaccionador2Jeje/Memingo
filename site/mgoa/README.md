# MGOA Registry

The MGOA Registry is the public package catalog for the Memingo programming language. It is hosted inside the Memingo GitHub Pages site and reads the existing registry index at `index.json`.

## Website

The static portal is served from this directory:

- `index.html` — package catalog and publishing guide entry point.
- `assets/registry.css` — responsive dark UI.
- `assets/registry.js` — client-side registry reader, search, filters and package details.
- `index.json` — machine-readable package registry.
- `packages/` — published ZIP archives and SHA-256 checksum files.

The portal reads the same JSON index used by the MGOA CLI. It does not maintain a second catalog.

## Publishing

Package publishing is currently performed by the MGOA CLI:

```sh
export MGOA_PUBLISH_TOKEN="YOUR_GITHUB_TOKEN"
mgoa publish .
```

The publisher validates the package manifest, creates a ZIP archive and checksum, updates `index.json`, and commits the release to the configured repository branch. GitHub Pages then deploys the updated `site/` directory.

See [MGOA publishing documentation](../../docs/MGOA_PUBLISHING.md).

## Security model

- Never put a GitHub token in website JavaScript, HTML, package manifests or committed files.
- Community packages remain unapproved unless separately curated.
- Package versions are immutable; publish a new version rather than replacing an existing release.
- Consumers verify SHA-256 before installing package archives.

## Local preview

From the repository root, serve the `site/` directory with any static HTTP server, then open `/mgoa/`. Do not open the HTML file directly: browsers block some local fetch requests for JSON files.
