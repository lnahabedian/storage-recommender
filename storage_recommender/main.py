"""HTTP service that stores GCS cost data in BigQuery."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncGenerator
from collections.abc import Sequence

from fastapi import FastAPI
from gcloud.aio.bigquery import Job
from gcloud.aio.bigquery import Table
from gcloud.aio.storage import Storage
from pydantic import BaseModel

from .constants import AT_REST_COSTS_PER_GB
from .constants import OTHERS_CLASS_A_COSTS
from .constants import OTHERS_CLASS_B_COSTS
from .constants import SINGLE_CLASS_A_COSTS
from .constants import SINGLE_CLASS_B_COSTS
from .constants import STORAGE_CLASSES
from .data_retriever import DataRetriever
from .data_row import BucketConfigRow


@contextlib.asynccontextmanager
async def lifespan(app_: FastAPI) -> AsyncGenerator[None, None]:
    """Set up logging and share a storage client while the app is running."""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s %(levelname)s %(name)s: %(message)s'
    )

    app_.state.storage = Storage()
    yield
    await app_.state.storage.close()

    # Stop the loop to make sure that we will be notified about dangling tasks.
    logger.info('Stopping event loop')
    loop = asyncio.get_event_loop()
    loop.stop()


app = FastAPI(
    title='storage-recommender',
    summary='Storing data into BQ to '
    'storage analysis',
    contact={
        'name': 'Leandro Nahabedian',
        'url': 'https://github.com/lnahabedian/storage-recommender',
    },
    lifespan=lifespan
)

logger = logging.getLogger('storage-recommender')


@app.get('/')
async def root() -> dict[str, str]:
    """Report that the service is up."""
    return {'message': 'OK'}


@app.get('/recommend')
async def recommend(dryrun: bool = False) -> dict[str, str]:
    """Retrieve GCS data from Google metrics and write it into BigQuery.

    Background Cloud Run handler to be triggered periodically. Nothing is
    written when dryrun is set.
    """
    bucket_config = build_buckets_config()
    project = await app.state.storage.token.get_project()
    data_retriever = DataRetriever(project, app.state.storage)
    await data_retriever.retrieve_data(bucket_config)

    if not dryrun:
        tables: dict[str, Sequence[BaseModel]] = {
            'gcs_bucket_config': bucket_config,
            'gcs_buckets': data_retriever.buckets,
            'gcs_operations': data_retriever.operations,
            'gcs_replications': data_retriever.replications,
        }

        for table_name, rows in tables.items():
            await drop_table(project, table_name)
            await store_table(project, table_name, rows)

    return {'message': 'Recommend OK'}


async def drop_table(project: str, name: str) -> None:
    """Delete all the rows of a table in the billing dataset."""
    async with Job(project=project) as job:
        query = f'TRUNCATE TABLE `{project}.billing.{name}`'
        response = await job.query(  # type: ignore[attr-defined]
            {'query': query, 'useLegacySql': False}
        )
        logger.info(
            '%s rows were TRUNCATED ', response['dmlStats']['deletedRowCount']
        )


async def store_table(
    project: str, name: str, rows: Sequence[BaseModel]
) -> None:
    """Insert rows into a table in the billing dataset.

    Raises RuntimeError if BigQuery rejects any row.
    """
    async with Table(
        dataset_name='billing', table_name=name, project=project
    ) as table:
        data = [row.model_dump() for row in rows]
        response = await table.insert(data)  # type: ignore[attr-defined]
        logger.info('INSERT output: %s', response)
        # BigQuery reports rejected rows in a successful response
        if response.get('insertErrors'):
            raise RuntimeError(
                f'Rows rejected by BigQuery table {name}: '
                f'{response["insertErrors"]}'
            )


def build_buckets_config() -> list[BucketConfigRow]:
    """Return the prices of every location and storage class combination."""
    result: list[BucketConfigRow] = []
    config_id = 0
    for location, at_rest_costs in AT_REST_COSTS_PER_GB.items():
        for index, storage_class in enumerate(STORAGE_CLASSES):
            if location.startswith('region'):
                price_a = SINGLE_CLASS_A_COSTS[index]
                price_b = SINGLE_CLASS_B_COSTS[index]
            else:
                price_a = OTHERS_CLASS_A_COSTS[index]
                price_b = OTHERS_CLASS_B_COSTS[index]

            result.append(BucketConfigRow(
                config_id=config_id, location=location,
                storage_class=storage_class,
                dual_region=int(location.startswith('dual')),
                multi_region=int(location.startswith('multi')),
                price_at_rest=at_rest_costs[index],
                price_class_a=price_a,
                price_class_b=price_b,
            ))
            config_id += 1

    return result
