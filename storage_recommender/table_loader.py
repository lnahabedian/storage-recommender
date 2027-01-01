"""Replace the content of BigQuery tables."""

import asyncio
import json
import logging
import uuid
from collections.abc import Sequence
from typing import Any

from gcloud.aio.bigquery import Job
from gcloud.aio.bigquery import Table
from pydantic import BaseModel

from .constants import BIGQUERY_BASE_URL
from .constants import DATASET

LOAD_TIMEOUT_SECONDS = 120
POLL_INTERVAL_SECONDS = 1

logger = logging.getLogger(__name__)


async def replace_table(
    project: str, name: str, rows: Sequence[BaseModel]
) -> None:
    """Replace all the rows of an existing table in the billing dataset.

    Rows are replaced in a single step: if anything fails, the table keeps the
    old ones. Raises RuntimeError if the load fails, or TimeoutError if it
    doesn't finish in time.
    """
    if not rows:
        await truncate_table(project, name)
        return

    table = Table(dataset_name=DATASET, table_name=name, project=project)
    try:
        job = await start_load(table, project, rows)
        await wait_for_job(table, project, job)
    finally:
        await table.close()
    logger.info('Table %s replaced with %s rows', name, len(rows))


async def truncate_table(project: str, name: str) -> None:
    """Delete all the rows of a table in the billing dataset."""
    job = Job(project=project)
    try:
        query = f'TRUNCATE TABLE `{project}.{DATASET}.{name}`'
        await job.query({'query': query, 'useLegacySql': False})
    finally:
        await job.close()
    logger.info('Table %s emptied: there are no new rows', name)


def build_load_body(
    project: str, name: str, rows: Sequence[BaseModel], boundary: str
) -> bytes:
    """Build a multipart body with the job configuration and its rows."""
    config = {
        'configuration': {
            'load': {
                'destinationTable': {
                    'projectId': project, 'datasetId': DATASET, 'tableId': name
                },
                'sourceFormat': 'NEWLINE_DELIMITED_JSON',
                # The table must exist, and keeps its schema
                'createDisposition': 'CREATE_NEVER',
                'writeDisposition': 'WRITE_TRUNCATE_DATA',
                # Skip the fields without a column in the table
                'ignoreUnknownValues': True
            }
        }
    }
    data = '\n'.join(row.model_dump_json() for row in rows)
    return (
        f'--{boundary}\r\n'
        'Content-Type: application/json; charset=UTF-8\r\n\r\n'
        f'{json.dumps(config)}\r\n'
        f'--{boundary}\r\n'
        'Content-Type: application/octet-stream\r\n\r\n'
        f'{data}\r\n'
        f'--{boundary}--\r\n'
    ).encode()


async def start_load(
    table: Table, project: str, rows: Sequence[BaseModel]
) -> dict[str, Any]:
    """Upload the rows in a load job and return the job."""
    boundary = uuid.uuid4().hex
    headers = await table.headers()
    headers['Content-Type'] = f'multipart/related; boundary={boundary}'
    response = await table.session.post(
        f'{BIGQUERY_BASE_URL}/upload/bigquery/v2/projects/{project}/jobs',
        data=build_load_body(project, table.table_name, rows, boundary),
        headers=headers, params={'uploadType': 'multipart'}, timeout=60
    )
    job: dict[str, Any] = await response.json()
    return job


async def wait_for_job(
    table: Table, project: str, job: dict[str, Any]
) -> None:
    """Wait until a job is done, raising RuntimeError if it failed."""
    job_id = job['jobReference']['jobId']
    # Jobs outside the US and EU multi-regions are only found by location
    location = job['jobReference'].get('location')
    params = {'location': location} if location else {}

    async with asyncio.timeout(LOAD_TIMEOUT_SECONDS):
        while job.get('status', {}).get('state') != 'DONE':
            await asyncio.sleep(POLL_INTERVAL_SECONDS)
            response = await table.session.get(
                f'{BIGQUERY_BASE_URL}/bigquery/v2/projects/{project}'
                f'/jobs/{job_id}',
                headers=await table.headers(), params=params
            )
            job = await response.json()

    if 'errorResult' in job['status']:
        raise RuntimeError(
            f'BigQuery could not load table {table.table_name}: '
            f'{job["status"].get("errors") or job["status"]["errorResult"]}'
        )
