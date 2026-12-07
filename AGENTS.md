# Repository instructions

- Support Python 3.11+ with standard-library-first code and deterministic tests.
- Keep all external discovery disabled by default; never treat a bare X URL as downloadable media.
- Preserve source and spool files on errors. Never overwrite differing archive content or use destructive sync.
- Persist the Eastern first-validation timestamp and archive key before any upload attempt.
- Keep credentials, OAuth data, remote names, fixture output, state databases, media, and logs out of Git.
- Run `python -m unittest discover -s tests -v`, `python -m compileall -q src tests`, and the README demo before handoff.
- Put operator commands and environment setup in README.md; keep this file concise.
