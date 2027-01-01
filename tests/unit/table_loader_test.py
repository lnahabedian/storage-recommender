"""Tests for the table replacement, using a fake BigQuery session."""

import json
import types

import pytest

from storage_recommender import table_loader
from storage_recommender.data_row import OperationsRow

ROWS = [
    OperationsRow(
        bucket_name=name, class_a_count=1, class_b_count=2, class_f_count=3,
        deletions_count=4
    )
    for name in ('one', 'two')
]


def job(state, **status):
    """Build a job as returned by BigQuery."""
    return {
        'jobReference': {'jobId': 'id', 'location': 'us-east4'},
        'status': {'state': state, **status}
    }


class FakeBigQuery:
    """Stand in for Table and Job, answering with the given jobs in order."""

    def __init__(self, *jobs):
        """Set the answers of the upload and of each status request."""
        self.jobs = list(jobs)
        self.requests = []
        self.queries = []
        self.closed = False
        self.session = self
        self.table_name = 'gcs_operations'

    async def headers(self):
        """Return fake credentials."""
        return {'Authorization': 'Bearer token'}

    async def answer(self, method, url, **kwargs):
        """Record a request and return the next job."""
        self.requests.append((method, url, kwargs))
        content = self.jobs.pop(0)

        async def json_():
            return content
        return types.SimpleNamespace(json=json_)

    async def post(self, url, **kwargs):
        """Answer to an upload."""
        return await self.answer('POST', url, **kwargs)

    async def get(self, url, **kwargs):
        """Answer to a status request."""
        return await self.answer('GET', url, **kwargs)

    async def query(self, request):
        """Record a query."""
        self.queries.append(request['query'])

    async def close(self):
        """Record that the session was closed."""
        self.closed = True


@pytest.fixture
def replace(monkeypatch):
    """Return a function that replaces a table with the given answers."""
    monkeypatch.setattr(table_loader, 'POLL_INTERVAL_SECONDS', 0)

    async def run(fake, rows):
        monkeypatch.setattr(table_loader, 'Table', lambda **_kwargs: fake)
        monkeypatch.setattr(table_loader, 'Job', lambda **_kwargs: fake)
        await table_loader.replace_table('project', 'gcs_operations', rows)
    return run


@pytest.mark.asyncio
async def test_rows_are_replaced_in_a_single_job(replace):
    """One upload has all the rows and replaces the old ones."""
    fake = FakeBigQuery(job('PENDING'), job('RUNNING'), job('DONE'))
    await replace(fake, ROWS)

    assert [method for method, _, _ in fake.requests] == ['POST', 'GET', 'GET']
    assert not fake.queries
    assert fake.closed

    body = fake.requests[0][2]['data'].decode()
    boundary = fake.requests[0][2]['headers']['Content-Type'].split('=')[1]
    _, config, data, end = body.split(f'--{boundary}')
    load = json.loads(config.split('\r\n\r\n')[1])['configuration']['load']
    assert load['writeDisposition'] == 'WRITE_TRUNCATE_DATA'
    assert load['destinationTable']['tableId'] == 'gcs_operations'
    lines = data.split('\r\n\r\n')[1].strip().split('\n')
    assert [json.loads(line) for line in lines] == [
        row.model_dump() for row in ROWS
    ]
    assert end == '--\r\n'


@pytest.mark.asyncio
async def test_job_is_requested_in_its_location(replace):
    """Jobs in a single region can't be found without their location."""
    fake = FakeBigQuery(job('RUNNING'), job('DONE'))
    await replace(fake, ROWS)
    assert fake.requests[1][2]['params'] == {'location': 'us-east4'}


@pytest.mark.asyncio
async def test_failed_job_is_an_error(replace):
    """The reason of the failure is reported and nothing is truncated."""
    fake = FakeBigQuery(
        job('RUNNING'), job('DONE', errorResult={'message': 'bad row'})
    )
    with pytest.raises(RuntimeError, match='gcs_operations.*bad row'):
        await replace(fake, ROWS)
    assert not fake.queries
    assert fake.closed


@pytest.mark.asyncio
async def test_endless_job_is_an_error(monkeypatch, replace):
    """The request doesn't hang if the job never ends."""
    monkeypatch.setattr(table_loader, 'LOAD_TIMEOUT_SECONDS', 0.05)
    fake = FakeBigQuery(*[job('RUNNING')] * 100000)
    with pytest.raises(TimeoutError):
        await replace(fake, ROWS)
    assert fake.closed


@pytest.mark.asyncio
async def test_no_rows_empties_the_table(replace):
    """Old rows are deleted when there is nothing to replace them."""
    fake = FakeBigQuery()
    await replace(fake, [])
    assert fake.queries == ['TRUNCATE TABLE `project.billing.gcs_operations`']
    assert not fake.requests
