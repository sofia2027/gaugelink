# Releasing

GitHub sends each release to PyPI. There is no token to store or paste.

1. Set the new version in `pyproject.toml` and `src/gaugelink/__init__.py`, and describe the
   changes in `CHANGELOG.md`.
2. Run `pytest -m network`, which downloads a small real river map. GitHub runs the other tests.
3. If the list of splits has changed, run `python tools/splits.py`. It fills in the numbers and
   checks every split against the river maps.
4. If the way gauges are placed has changed, run `benchmarks/accuracy.py` and update the
   numbers in `benchmarks/README.md` and `README.md`.
5. Push to `main` and wait for the checks to pass. If the notebook needs the new version, it
   does not run until the release is out, so do the next step right after.
6. On GitHub, open **Releases > Draft a new release**, create the tag `v` plus the version
   (for example `v0.1.0`), and publish it.

PyPI accepts a version number only once, even if that release is deleted later.
