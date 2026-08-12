# Planning documents — proposals, not shipped features

Everything in this directory is a **design proposal or working note**. These
documents describe what someone considered building. They are **not**
documentation of features that exist.

Several have titles that read like completed work (`PLAN_dagster_integration.md`,
`PLAN_airflow_operator.md`, `PLAN_vault_provider.md`, …). Treat all of them as
speculative unless the feature also appears in the user documentation.

**To find out what Quivra actually does, use these instead:**

| For | See |
|---|---|
| Getting started | [../GETTING_STARTED.md](../GETTING_STARTED.md) |
| Every config key | [../CONFIG_REFERENCE.md](../CONFIG_REFERENCE.md) |
| Every available metric | [../METRICS.md](../METRICS.md) |
| CLI commands and flags | [../CLI.md](../CLI.md) |

If a command or option appears only in this directory, it does not exist. The
authoritative list of subcommands is always `quivra --help`.

These files are excluded from the published documentation site (see
`exclude_docs` in `mkdocs.yml`) but remain in the repository for design history.
