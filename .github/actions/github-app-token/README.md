# Get a GitHub App token

Gives a job a GitHub token that lasts up to one hour and works only for the
current repository. No GitHub secret is needed: the job signs in to AWS with OIDC,
and AWS KMS signs the App's login. The App's private key never leaves KMS.

Run it only on a GitHub-hosted runner, so the token never reaches a machine that
is kept between jobs.

| Input | Value |
|---|---|
| `client-id` | Client ID of the GitHub App |
| `role-arn` | AWS role that may call `kms:Sign` with the key |
| `kms-key` | ARN of the RSA 2048 signing key |
| `permissions` | JSON object of the permissions the token needs |

The job must have `id-token: write`. A signature can be used for every repository
the App is installed on, so the role must trust only a reviewed workflow. Limit it
with the `job_workflow_ref` claim, not only the repository name.

## Use it for package updates

`package_update.yml` uses this action when `github_app` is set. The runner that
updates the packages never sees the token. It passes the change to a second,
GitHub-hosted job, which opens the pull request and then cancels the token. That
job is in `open_package_pr.yml`, the only file the AWS role trusts, because
`package_update.yml` also runs project code.

```yaml
jobs:
  python-shared-workflow:
    permissions:
      contents: read
      id-token: write
    uses: tryagainconcepts/reusable-github-workflows/.github/workflows/package_update.yml@main
    with:
      github_app: true
    secrets:
      pipy_registry_auth: ${{ format('{0}:{1}', secrets.UV_INDEX_PRIVATE_REGISTRY_USERNAME, secrets.UV_INDEX_PRIVATE_REGISTRY_PASSWORD) }}
```

Keep the caller's other inputs and secrets, and remove `checkout_token`. The run
must be on `main`. The organisation variables `PACKAGE_BOT_CLIENT_ID`,
`PACKAGE_BOT_ROLE_ARN` and `PACKAGE_BOT_KMS_KEY` must be available to the repository.

## Test

```bash
python3 -m unittest discover -s .github/actions/github-app-token
```
