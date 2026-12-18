# Application environment

For `python-ci.yml` and `deploy.yml`, add both secrets to the calling job.
Restrict access to the intended repositories.

```yaml
secrets:
  OP_SERVICE_ACCOUNT_TOKEN: ${{ secrets.OP_SERVICE_ACCOUNT_TOKEN }}
  OP_ENVIRONMENT_ID: ${{ secrets.OP_ENVIRONMENT_ID }}
```

If the ID secret is absent or empty, both workflows use the caller's
`OP_ENVIRONMENT_ID` Actions variable. For `package_update.yml`, set that
variable and forward only the service account token for 1Password.

A forwarded token selects 1Password. Missing ID or failed reads stop the job.
The action masks values and exports the entire Environment through GITHUB_ENV
for subsequent steps, without creating a file. Only use an Environment safe
for all code in that job, including same-repository pull requests. Callers
requiring a physical .env should migrate to process variables first.

Without a token the action decodes the legacy file if supplied. Python CI
also exports KEY=value lines. For single-line legacy values, matching outer
single or double quotes are removed for export and masking. Spaces inside the
quotes are retained. No shell expansion or escape processing is performed.
Unquoted values, the original file bytes and 1Password values stay unchanged.
With neither secret the action does nothing.
Runners need Python 3 and network access for the CLI installer and 1Password.

## Shared test service URLs

In `python-ci.yml`, callers can forward `ANALYTICS_API_URL`, `PANCAKE_API_URL`,
`NOTIFICATION_API_URL` and `CHAT_SERVICE_API_URL` individually as optional
secrets. Restrict each organization secret to the repositories that test
against that service. Use test accounts and sandbox notification delivery.

The test step uses only the forwarded secrets for these four URLs.
Each caller requires the URLs it consumes before starting tests.
Callers map these to their application prefixes in `test_script`. For example,
Enterprise passes `PANCAKE_API_URL: ${{ secrets.PANCAKE_API_URL }}` under
the calling job's `secrets` and runs the following before its tests.

```sh
export ENTERPRISE_PANCAKE_API_URL="${PANCAKE_API_URL:?Required for integration tests}"
```

These workflow inputs are only exposed to the test step. Do not put
credential-bearing URLs directly in shell scripts or print them.
