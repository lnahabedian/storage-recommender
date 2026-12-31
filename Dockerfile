# syntax=docker/dockerfile:1.3
FROM python:3.11.4-slim-bookworm as environment

RUN rm -f /etc/apt/apt.conf.d/docker-clean && \
    echo 'Binary::apt::APT::Keep-Downloaded-Packages "true";' > /etc/apt/apt.conf.d/keep-cache
RUN --mount=type=cache,target=/var/cache/apt \
    --mount=type=cache,target=/var/lib/apt \
    apt-get update -qy && \
    apt-get install -qy --no-install-recommends \
        curl

RUN curl -sSL https://install.python-poetry.org | python3 -
ENV PATH="/root/.local/bin:${PATH}"

RUN poetry config virtualenvs.create false

WORKDIR /app
COPY pyproject.toml poetry.lock ./
RUN --mount=type=cache,target=/root/.cache/pypoetry \
    poetry install --no-root --only main

FROM environment as test_environment

COPY storage_recommender ./storage_recommender
COPY tests ./tests
RUN --mount=type=cache,target=/root/.cache/pypoetry \
    poetry install

ENTRYPOINT [ "poetry", "run", "pytest" ]
CMD [ "tests/" ]


FROM environment as application

WORKDIR /
COPY storage_recommender/ /app

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
