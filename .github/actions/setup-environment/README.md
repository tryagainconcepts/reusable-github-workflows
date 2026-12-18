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

Without a token, the action skips setup. A token requires an Environment ID.
A missing ID or failed read stops the job. The action masks values and exports
them unchanged through `GITHUB_ENV`. It never creates or removes a `.env` file.
Use an Environment safe for all subsequent steps, including code from
same-repository pull requests. Runners need Python 3 and network access
for the CLI installer and 1Password.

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
