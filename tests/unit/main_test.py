"""Tests for the service, without calling BigQuery."""

import types

import pytest

from storage_recommender import main
from storage_recommender.data_row import OperationsRow

ROW = OperationsRow(bucket_name='us', class_a_count=1, class_b_count=2,
                    class_f_count=3, deletions_count=4)


def fake_table(response, inserted=None):
    """Return a Table class whose inserts answer the given response."""
    class Table:
        """Fake BigQuery table."""

        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            pass

        async def insert(self, rows):
            if inserted is not None:
                inserted.extend(rows)
            return response
    return Table


@pytest.mark.asyncio
async def test_store_table(monkeypatch):
    """Rows are inserted as dictionaries."""
    inserted = []
    monkeypatch.setattr(main, 'Table', fake_table({'kind': 'ok'}, inserted))
    await main.store_table('project', 'gcs_operations', [ROW])
    assert inserted == [{
        'bucket_name': 'us', 'class_a_count': 1, 'class_b_count': 2,
        'class_f_count': 3, 'deletions_count': 4,
    }]


@pytest.mark.asyncio
async def test_store_table_fails_on_rejected_rows(monkeypatch):
    """Rejected rows are an error."""
    monkeypatch.setattr(main, 'Table', fake_table(
        {'insertErrors': [{'index': 0}]}))
    with pytest.raises(RuntimeError, match='gcs_buckets'):
        await main.store_table('project', 'gcs_buckets', [ROW])


@pytest.mark.asyncio
async def test_tables_are_untouched_when_retrieval_fails(monkeypatch):
    """Old data is kept when there is no new data."""
    touched = []

    async def fail(*_args):
        raise RuntimeError('no data')

    async def touch(*args):
        touched.append(args)

    async def get_project():
        return 'project'

    token = types.SimpleNamespace(get_project=get_project)
    monkeypatch.setattr(main.app.state, 'storage',
                        types.SimpleNamespace(token=token), raising=False)
    monkeypatch.setattr(main.DataRetriever, 'retrieve_data', fail)
    monkeypatch.setattr(main, 'drop_table', touch)
    monkeypatch.setattr(main, 'store_table', touch)

    with pytest.raises(RuntimeError, match='no data'):
        await main.recommend(dryrun=False)
    assert not touched


def test_build_buckets_config():
    """There is a row per location and storage class."""
    rows = main.build_buckets_config()
    assert [row.config_id for row in rows] == list(range(132 * 4))
    row = next(row for row in rows
               if row.location == 'dual-region-US-CENTRAL1+US-WEST1'
               and row.storage_class == 'NEARLINE')
    assert (row.dual_region, row.multi_region) == (1, 0)
    assert (row.price_at_rest, row.price_class_a) == (0.022, 0.02)
