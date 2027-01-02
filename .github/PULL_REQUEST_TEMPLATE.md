## What and why

<!-- What does this change, and what problem does it solve? Link the issue, for example "Fixes #123". -->

## How it was tested

<!-- Commands, new or changed tests, and what you checked by hand. -->

## Checklist

- [ ] `make check` passes (ruff, format, mypy, pytest)
- [ ] `make frontend-check` passes, if `frontend/` changed
- [ ] `make e2e` passes, if the website or the API behaves differently
- [ ] New behaviour has a test
- [ ] The documentation describes the new state, and `CHANGELOG.md` has a line if users notice the change
- [ ] Model requests and searches stay within a limit
- [ ] No keys, tokens or personal data are in the diff
