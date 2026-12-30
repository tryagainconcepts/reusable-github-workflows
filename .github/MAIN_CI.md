# Main CI after automatic merges

The reusable Python workflow merges PRs labelled `automerge` into `main`
using `GITHUB_TOKEN`. It then dispatches the calling workflow on `main`,
because merges made with that token do not trigger push workflows.
No PAT is required for this merge and dispatch path.

Configure the **caller repository's workflow**, on its default branch:

```yaml
name: CI

on:
  pull_request:
  push:
    branches: [main]
  workflow_dispatch:

permissions:
  contents: write
  pull-requests: write
  actions: write

jobs:
  python-shared-workflow:
    uses: tryagainconcepts/reusable-github-workflows/.github/workflows/python-ci.yml@main
    # Retain your existing inputs and secrets.
```

The dispatch targets the caller's workflow ID, obtained from the current run;
the workflow filename does not need to be `main.yml`. Dispatch inputs use their
defaults, so give any required inputs defaults that are appropriate for Main CI.
Keep the job enabled for dispatch events on `main`.

## Runner selection and notifications

GitHub bills every job on a hosted runner as at least one minute, so the
workflows skip short jobs that are not needed.

`Pick runner` is skipped when the caller sets `runs-on`. To skip it without
editing the workflow, set the Actions variable `CI_RUNS_ON` on a repository or
the organization to a label such as `self-hosted`, or a JSON array of labels.
The `runs-on` input takes priority. With a fixed self-hosted runner, jobs wait
when it is busy or offline and do not fall back to `ubuntu-latest`. Delete the
variable to restore the automatic choice.

In the Python workflow, pull requests send a notification only when a job
fails. Runs from pushes and dispatches always send one.

## Secret scanning

The build job runs TruffleHog OSS before lint. The selected build runner needs
Docker and jq. TruffleHog scans the commits introduced by a PR or push.
A manual dispatch, including the dispatch
after an automatic merge, scans the history reachable from the selected commit.
Pushes whose previous commit is unavailable also scan the reachable history.
Verified findings and findings whose verification returned an error fail the
build job. A failed scan stops the workflow before lint, blocking automatic
merges, releases, and deployments.
Callers do not need to supply a TruffleHog token or change their workflow inputs.

## Release and deployment triggers

Deployment and release processing require a successful build on `main` and
either a push or a workflow dispatch event. PR runs never deploy, including
after an automatic merge. Dispatch runs cannot auto-merge, preventing a loop.

Manual merges trigger Main CI through `push`; automatic merges trigger it through
`workflow_dispatch`. Repository merge rules still apply. If dispatch fails after
a merge, the dispatch step fails with recovery instructions; run the caller
workflow manually on `main` after fixing its trigger or permissions.

## Direct releases on main

After a successful Main CI build, the direct release job uses Python Semantic
Release 10.7.0 to calculate the next version from Conventional Commits. It updates
static `project.version` / `tool.poetry.version` fields in `pyproject.toml` and
`CHANGELOG.md`, then creates a commit such as:

```text
chore(main): release 0.191.0 [ci skip]
```

The job pushes that commit directly to `main` together with its `v0.191.0` tag
using an atomic, non-forced push. It then creates the GitHub Release. There is no
release PR, release branch, or extra CI dispatch for the release commit. Pushes
use `GITHUB_TOKEN`, so the release commit does not trigger another CI run.
Deployment checks out the exact release commit in the current Main CI run.

Existing `v` version tags remain the version baseline and the existing changelog
is preserved. Features bump minor, fixes/performance changes bump patch, and
breaking changes bump major (minor while below 1.0). Commits that do not request
a release leave the version alone; application deployment can still proceed.
The old Release Please configuration and manifest are no longer used. Custom
extra version files or versioning rules from that configuration need migration
before adopting this workflow. The `release_please_token` secret remains accepted
for caller compatibility but is unused.

Direct writes to `main` must be allowed for `GITHUB_TOKEN`; this workflow does
not bypass repository protection rules. Releases stop if `main` has advanced
since the tested commit. The atomic push also rejects concurrent main changes
without pushing a stray tag. The job keeps its historical `release-please` ID
for dependency compatibility, but is displayed as **Direct release on main**.

If a run fails after pushing the commit/tag but before creating the GitHub
Release, dispatch Main CI on that release commit to retry GitHub Release
creation. Existing GitHub Releases are left intact.

## AWS login without keys

Set `aws_role_arn` to deploy and publish with a short-lived AWS role instead of
`aws_key_id` and `aws_secret`. The calling job must also grant
`id-token: write`. Setting `permissions` removes every permission not listed,
so list all four:

```yaml
jobs:
  python-shared-workflow:
    permissions:
      actions: write
      contents: write
      id-token: write
      pull-requests: write
    uses: tryagainconcepts/reusable-github-workflows/.github/workflows/python-ci.yml@main
    with:
      aws_role_arn: arn:aws:iam::<account-id>:role/<role>
```

Create the role first. Main CI logs in once before it releases a version, so a
missing role or permission stops the run before anything is tagged.

Callers without `aws_role_arn` need no change and keep using their keys.

## Dotenv policy

The reusable Python build checks the caller's entire Git index immediately
after checkout on every build, including main. It also checks existing tracked
files. Ignored, untracked local settings are outside the scan. Keep actual
values in 1Password or the caller's secret store.

Only regular UTF-8 files named `.env.example` or `.env.<name>.example` are
allowed, including in subdirectories. Use empty assignments, blank lines and
full-line comments. Do not put secrets in comments.

```dotenv
# Service settings
API_KEY=
PORT=
```

Defaults, placeholders, quotes, variable references and inline comments after
the equals sign are rejected. Remove private files from tracking with
`git rm --cached -- path/to/.env.test` and add them to the caller's ignore
rules. Rotate exposed credentials separately.

For local enforcement, copy the `check-env` repository block from the
[shared configuration](../.pre-commit-config.yaml) into the caller's
`.pre-commit-config.yaml`, or refresh the shared config with
`make config-develop` if the caller uses the shared Make targets.
Run `uvx pre-commit install`, then `uvx pre-commit run check-env --all-files`.
Normal commits check staged contents only. The CI check runs independently
of the caller's hook installation.

The hook and composite action share one checker. When updating it, commit
the implementation first and pin both consumers to that commit.

## Gitleaks

The shared Python workflow runs the pinned Gitleaks CLI before TruffleHog,
using the same base and head commits. This includes intermediate commits.
If the range resolver has no usable base, it scans reachable history.
The deployment job depends on the build passing. Configure the caller's
build as a required check to block merges after a failure.

For local checks, refresh the shared config with `make config-develop`
if the caller uses the shared Make targets. For a customized config, copy
the top-level hook settings and the first repository block from
[the shared config](../.pre-commit-config.yaml). Install both Git hooks:

```sh
uvx pre-commit install --hook-type pre-commit --hook-type pre-push
uvx pre-commit run gitleaks-staged
uvx pre-commit run gitleaks-outgoing --hook-stage pre-push --from-ref origin/main --to-ref HEAD
```

The commit hook scans the staged diff. The push hook uses the outgoing
range provided by pre-commit. Push one ref at a time because pre-commit
only supplies one range per push. With no base, the hook scans the local
branch's history. Local hooks can be bypassed. CI runs after a push and
cannot prevent exposure on the remote.

The [shared policy](actions/gitleaks/gitleaks.toml) extends the built-in
provider rules with credential-bearing URLs (including notebook output),
literal Basic headers, service credentials and high-entropy token assignments.
The scan is offline after the initial checksum-verified download from GitHub
Releases. It requires Python 3, Git and curl on Linux or macOS (x64 or ARM64).
The cached archive is verified on each use. Findings show only the file,
line, rule and commit. Local ignore files and inline allow comments do not
disable the shared rules. Use synthetic fixtures assembled at runtime when
testing credential handling.

Remove flagged values from every affected commit before pushing. Rotate
credentials if they have reached a remote or been shared elsewhere.
When changing the scanner or policy, publish the implementation commit
first, then update the pinned hook and action references together.
