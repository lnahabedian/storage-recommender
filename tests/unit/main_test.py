"""Tests for the service, without calling BigQuery."""

import types

import pytest

from storage_recommender import main

TABLES = [
    'gcs_bucket_config', 'gcs_buckets', 'gcs_operations', 'gcs_replications'
]


@pytest.fixture
def replaced(monkeypatch):
    """Fake the external services and return the names of written tables."""
    names = []

    async def replace_table(_project, name, _rows):
        names.append(name)

    async def retrieve_data(*_args):
        pass

    async def get_project():
        return 'project'

    token = types.SimpleNamespace(get_project=get_project)
    monkeypatch.setattr(
        main.app.state, 'storage', types.SimpleNamespace(token=token),
        raising=False
    )
    monkeypatch.setattr(main.DataRetriever, 'retrieve_data', retrieve_data)
    monkeypatch.setattr(main, 'replace_table', replace_table)
    return names


@pytest.mark.asyncio
@pytest.mark.parametrize('dryrun,expected', [(False, TABLES), (True, [])])
async def test_recommend(replaced, dryrun, expected):
    """All the tables are written, unless it is a dry run."""
    await main.recommend(dryrun=dryrun)
    assert replaced == expected


@pytest.mark.asyncio
async def test_tables_are_untouched_when_retrieval_fails(
    monkeypatch, replaced
):
    """Old data is kept when there is no new data."""
    async def fail(*_args):
        raise RuntimeError('no data')

    monkeypatch.setattr(main.DataRetriever, 'retrieve_data', fail)
    with pytest.raises(RuntimeError, match='no data'):
        await main.recommend(dryrun=False)
    assert not replaced


def test_recommend_is_only_available_with_post():
    """A GET request must not change any data."""
    methods = {route.path: route.methods for route in main.app.routes}
    assert methods['/recommend'] == {'POST'}


def test_build_buckets_config():
    """There is a row per location and storage class."""
    rows = main.build_buckets_config()
    assert [row.config_id for row in rows] == list(range(132 * 4))
    row = next(
        row for row in rows
        if row.location == 'dual-region-US-CENTRAL1+US-WEST1'
        and row.storage_class == 'NEARLINE'
    )
    assert (row.dual_region, row.multi_region) == (1, 0)
    assert (row.price_at_rest, row.price_class_a) == (0.022, 0.02)
