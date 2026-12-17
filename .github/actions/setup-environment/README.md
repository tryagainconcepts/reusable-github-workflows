# Application environment

For python-ci.yml, deploy.yml and package_update.yml, set the Actions variable
`OP_ENVIRONMENT_ID` on the caller repository or its organization. Restrict
the variable and service account secret to the intended repositories.
Add these entries to the calling job's existing secrets mapping.

```yaml
secrets:
  OP_SERVICE_ACCOUNT_TOKEN: ${{ secrets.OP_SERVICE_ACCOUNT_TOKEN }}
  env_base64: ${{ secrets.ENV_BASE64 }}
```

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
