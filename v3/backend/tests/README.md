# Testing the v3 backend

## Native and PostgreSQL tests

Run from `v3/backend` with Python 3.12 in a separate virtual environment.
The suite uses OpenSSL for local certificates and exercises the Linux packet
capture tests when TShark and libseccomp are available.

```sh
python -m pip install -r tests/requirements-unit.txt
python -m pytest tests -o 'python_files=test_*.py' -q -rs
```

To include migration, queue and dashboard SQL tests, set both
`IRIS_ASSIGNMENT_TEST_URL` and `MAXPATROL_TEST_POSTGRES_URL` to a **disposable
PostgreSQL 18 database** before running pytest. They accept SQLAlchemy URLs.
These tests create and drop schemas or tables. Never point them at an existing
IRIS database. Without those variables pytest reports the database tests as
skipped. See [the v3 backend job](../../../.github/workflows/ci.yml) for an
example with a temporary PostgreSQL service.

To run just the bootstrap and rotation regressions, use
`python -m pytest tests/test_alert_bootstrap.py tests/test_alert_assignment.py -q -rs`.
The separate nginx discovery test requires explicit Docker opt-in.

## Integration tests

The `tests_*.py` modules use a separate integration harness. Some of them
manage containers via [iris.py](iris.py) and [docker-compose.test.yml](../docker-compose.test.yml).
Use an isolated test host with disposable services and storage. Confirm the
target configuration and image names before running any integration test.
For example, from `v3/backend/tests` on that host, select one test with

```sh
python -m unittest tests_rest_assets.TestsRestAssets.test_create_asset_should_return_201
```

For the existing local application follow the [v3 runbook](../../README.md)
and [workspace data preservation rules](../../../AGENTS.md).
