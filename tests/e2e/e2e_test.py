"""End-to-end test: needs a running service with GCP credentials."""

import aiohttp
import pytest

URL = 'http://storage_recommender:8080/'


@pytest.mark.asyncio
async def test_retrieve_data():
    """A dry run retrieves all the data successfully."""
    async with aiohttp.ClientSession() as session:
        async with session.post(f'{URL}recommend?dryrun=1') as response:
            print(response)
            if response:
                content: dict[str, str] = await response.json(
                    content_type=None
                )
                assert content['message'] == 'Recommend OK'
