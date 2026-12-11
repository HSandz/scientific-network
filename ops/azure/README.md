# Production deployment

Cloudflare Pages serves the [React application](https://scientific-network-explorer.pages.dev/).
Caddy fronts FastAPI on the Azure VM. The API reads the enriched Neo4j graph and
versioned runtime artifacts. [Production health](https://scientific-network-api.eastasia.cloudapp.azure.com/api/health)

## Release paths

- [Frontend build and contract checks](../../.github/workflows/explorer-frontend.yml)
  validate Vite and Playwright. Cloudflare Pages handles frontend publication.
- [Azure API workflow](../../.github/workflows/deploy-azure-api.yml) builds and
  smoke-tests an amd64 image on GitHub, then delivers it to the VM using Azure
  OIDC and VM Run Command. Its push trigger is limited to API source and build inputs.
- [Azure Compose configuration](compose.yaml) defines the API, Neo4j and proxy
  wiring. The VM retains the graph volume and mounted artifact bundles separately
  from the application image.

## Runtime packaging

[Base artifact packaging](scripts/prepare-artifacts.py) requires the original
frozen v4 graph and the retained analysis and evidence summaries.
[Navigator packaging](scripts/prepare-navigator-artifacts.py) also requires the
local abstract vector store and affiliation index. The production bundle uses
`--activate-demo-cache-v4` to select the current recording. Build into a new
versioned directory and verify the generated manifest before activation. Keep
private source artifacts, credentials, and the SQLite vector index off Git.

## Verification and rollback

Check the live frontend and API build agreement, the health response and graph
inventory, and one recorded Ask trace. The expected production graph is
`enriched-cb371912e308`, with 50,144 nodes and 242,048 relationships. Use the
[CI image rollback tool](scripts/rollback-ci-image.py) for an application rollback
against the same database and artifact mounts. Keep graph import and graph
migration separate from app rollout.

The [original operations runbook](https://github.com/HSandz/scientific-network/blob/f79c7d882a7c06fc6e38a5a61046d9b73786e450/ops/azure/README.md)
documents VM setup, bootstrap, backup, and recovery.
