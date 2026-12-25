# Code Factory

Les [felles instruks](skills/code-factory/SKILL.md) ved arbeid med biblioteket. Hold metodekort og roller i én kilde. Kjør `uv run --locked python -m unittest -v` ved endringer. Bruk syntetiske data i tester.

Bruk [Engineering Standards](skills/code-factory/references/engineering/index.md) ved kodeendringer og gjennomgang. Etter endring av rollekort eller tilknyttede fagkort, kjør `uv run --locked python build_roles.py` og sjekk diffen i `runner/roles.json`.
