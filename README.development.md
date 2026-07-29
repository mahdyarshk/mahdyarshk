# Profile generator development

This repository renders public GitHub account data into two original, static SVG dashboards. It uses Python standard library only and supports Python 3.12+.

## Data contract

Generator reads public user and owned public repository fields from GitHub REST API. Counts cover repositories visible through that API at generation time. It deliberately does not estimate private work, contribution totals, lines of code, proficiency, or activity GitHub cannot attribute reliably.

`GITHUB_TOKEN` is optional locally and provided by GitHub Actions. Token is used only in `Authorization` header and never logged or cached. Cache contains public aggregate values only.

## Commands

```bash
python scripts/generate_profile.py --dry-run
python scripts/generate_profile.py
python scripts/generate_profile.py --check
python -m unittest discover -s tests -v
python -m compileall scripts
git diff --check
```

`--check` uses committed cache and makes no network request. Failed refresh preserves last successful cache and SVGs. Atomic writes and byte comparison avoid needless commits.

Workflow runs daily at `03:17 UTC` and on manual dispatch. API requests use bounded pagination, 15-second timeouts, three retries for transient failures, jittered backoff, and response-size checks.

## Generated files

- `assets/profile-light.svg`
- `assets/profile-dark.svg`
- `.cache/public-stats.json`

Never hand-edit generated files. Edit renderer, run generator, then tests.
