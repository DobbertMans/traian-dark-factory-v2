# Exposure, stage 3

The service in `stage-3/`: an HTTP API on one port, with its state in SQLite inside the
container. It needs Docker to build and run, and no network access once built.

## Build and start

From the repository root:

```sh
docker build -t exposure-stage-3 stage-3/
docker run -d --name exposure-stage-3 -e PORT=8080 -p 8080:8080 exposure-stage-3
```

The service is ready when the health check answers `200`:

```sh
curl -i http://localhost:8080/health
```

It starts empty. `POST /_test/reset` loads teams, deployments and tokens. To take over from a
service of an earlier stage, send the document its `GET /_test/export` returns to
`POST /_test/import`; the past can then be read from the day of that export on.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | `8080` | Port the service listens on; map the same port with `-p` |
| `DATA_DIR` | `/data` | Directory of the database file `exposure.db` |

## State and restarts

State is kept in the container's `/data`, so it survives `docker restart` and
`docker kill` followed by `docker start`. To keep it when the container is removed, add
`-v exposure-stage-3-data:/data` to `docker run`.

```sh
docker kill exposure-stage-3 && docker start exposure-stage-3
```

Stop and remove it with `docker rm -f exposure-stage-3`.

## Unit tests

From `stage-3/`, with Python 3.12 or newer:

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest tests
```
