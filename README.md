# spark-delta-unitycatalog Local Stack

This project wires together:

- Apache Spark 4.2.1 (Scala 2.13, Java 21, Python 3.14, Ubuntu 26.04)
- Delta Lake 4.4.1 (Spark extension + connector, `delta-spark_4.2_2.13`)
- Unity Catalog OSS 0.7.0 (server, Spark connector, and web UI)
- MinIO for S3-compatible object storage
- Dagster 1.13.17 for orchestration, backed by PostgreSQL

The stack runs with Docker Compose and uses a shared mounted path (`/tmp/uc`) so
Spark can read Delta table locations registered in Unity Catalog.

Persistent data is stored on the host under `./metadata`, not in Docker
named volumes. That means your catalog data and Spark dependency cache remain on
disk even if you remove containers or rebuild the stack:

| Path | Contents |
| --- | --- |
| `./metadata/minio` | MinIO object data (the `warehouse` bucket) |
| `./metadata/uc-db` | Unity Catalog H2 database — catalogs, schemas, tables |
| `./metadata/postgres` | Dagster run history and event logs |
| `./metadata/spark-events` | Spark event logs for the History Server |
| `./metadata/ivy` | Spark/Ivy dependency cache |
| `./metadata/uc` | Shared path mounted into Unity Catalog as `/tmp/uc` |

## Prerequisites

- Docker Desktop or Docker Engine with Compose v2 (BuildKit must be enabled — default since Docker 23)
- [Conda](https://docs.conda.io/) (Miniforge recommended) for the local Python environment

### Download dependencies

All Spark/Hadoop tarballs and Maven jars must be pre-downloaded before building the Docker image. Create the conda environment, then run the download script:

```bash
conda env create -f environment.yml
conda activate spark-delta-uc
python download_deps.py
```

This downloads into `spark/tar/` (tarballs) and `spark/jar/` (jars). Both directories are git-ignored. Files already present are skipped on re-runs.

The script reads all versions from `spark/Dockerfile` so there is no duplication — bump a version in the Dockerfile and re-run `download_deps.py` to refresh.

### Images built from source

Three services build from upstream source rather than pulling a published image,
because no suitable image exists:

| Service | Why | Build definition |
| --- | --- | --- |
| `minio` | MinIO publishes no pullable images any more (see below), and the release this stack pins carries the fix for GHSA-jjjj-jwhf-8rgr — privilege escalation via session policy bypass in service accounts and STS. | `minio/Dockerfile` |
| `unitycatalog` | UC publishes server images for minor releases only, so a patch release of the pinned jars has no image to pair with. Upstream does publish `unitycatalog/unitycatalog:v0.7.0`, but building keeps the server on exactly the tag `spark/Dockerfile` pins, whichever release that is. | `unitycatalog/Dockerfile` |
| `ui` | The `unitycatalog-ui` repo was archived in 2024 and merged into the main repo; its image has not been rebuilt since. Built from the tagged source, matching upstream's own compose file. | remote git build context in `docker-compose.yml` |

These need network access on first build and take several minutes (sbt, Go and
yarn builds). They are cached afterwards. Everything is pinned to an explicit
upstream tag or commit.

### MinIO publishes no images at all any more

As of 2026-12-03, MinIO has withdrawn the images it had already published, not
just stopped adding new ones: `minio/minio` and `minio/mc` return `pull access
denied` on Docker Hub and `quay.io/minio/*` returns `unauthorized`, for every
tag. Two parts of this stack used to depend on those images:

| Was | Now |
| --- | --- |
| `minio/Dockerfile` layered its built binary onto `minio/minio:RELEASE.2025-09-07T16-13-09Z` | Runtime base is `registry.access.redhat.com/ubi9/ubi-minimal:9.9`, assembled the way upstream's `Dockerfile.release` does — their `docker-entrypoint.sh`, licence files and env defaults, copied from the source checkout |
| `minio-setup` ran `minio/mc` to create the `warehouse` bucket | Runs `awscli`, already installed in the Spark image, against the MinIO endpoint |

Upstream's release image uses `ubi9/ubi-micro` plus a statically linked curl
fetched from a third party; `ubi-minimal` ships curl already, which keeps the
`minio` healthcheck working without that download. Nothing in the server image
comes from a MinIO-hosted artifact: the binary is built from the Git tag.

## Start the stack

```bash
docker compose up -d
```

Compose builds any missing images automatically. To rebuild explicitly:

```bash
docker compose build && docker compose up -d
```

The Unity Catalog UI is available at `http://localhost:3000`.
Dagster UI is available at `http://localhost:3001`.
Spark UI is exposed on `http://localhost:4040` while a Spark application is running
(Spark may move to `4041`/`4042` if those ports are already in use).
Spark History Server is exposed on `http://localhost:18080` and shows completed
applications from persisted event logs.
Dagster gRPC code server runs internally on port `4000`.

During startup, the one-shot `uc-rotate` service runs `scripts/rotate_uc_sts.py`
against MinIO, writes fresh STS credentials into `uc-conf/server.properties`, and
only then allows `unitycatalog` to start.

## Validate Unity Catalog is reachable

```bash
curl http://localhost:8080/api/2.1/unity-catalog/catalogs
```

You should see JSON output listing catalogs (for example, `unity`).

## Unity Catalog server configuration

Unity Catalog now loads configuration from `./uc-conf/server.properties` via a
directory mount to `/home/unitycatalog/etc/conf`.

Notes:

- Keep `uc-conf/server.properties` as the source-of-truth config file.
- Unity Catalog generates key/token artifacts in the same directory at runtime;
	these generated files are ignored by git.
- Temporary MinIO STS credentials are rotated automatically during
	`docker compose up` by the `uc-rotate` service.

If you need to inspect credential vending directly:

```bash
curl -sS -X POST http://localhost:8080/api/2.1/unity-catalog/temporary-path-credentials \
	-H 'Content-Type: application/json' \
	-d '{"url":"s3://warehouse/smoke_delta","operation":"PATH_CREATE_TABLE"}'
```

### Rotate MinIO STS credentials manually

For normal local startup, no manual action is required. `docker compose up -d`
already runs `uc-rotate` before Unity Catalog starts.

Use manual rotation only if credentials expire while the stack is already up, or
if you want to refresh `uc-conf/server.properties` without recreating the whole
stack.

Use AWS CLI against MinIO STS to mint temporary credentials, then write them to
`uc-conf/server.properties`.

1. Export the long-lived MinIO user credentials:

```bash
export AWS_ACCESS_KEY_ID=admin
export AWS_SECRET_ACCESS_KEY=password
export AWS_DEFAULT_REGION=us-east-1
```

2. Request temporary STS credentials:

```bash
aws --endpoint-url http://localhost:9000 sts assume-role \
	--role-arn arn:aws:iam::minio:user/admin \
	--role-session-name uc-session-$(date +%s) \
	--duration-seconds 3600 \
	--output json > /tmp/minio-sts.json
```

3. Extract values (for update + validation):

```bash
ACCESS_KEY=$(python3 -c "import json;print(json.load(open('/tmp/minio-sts.json'))['Credentials']['AccessKeyId'])")
SECRET_KEY=$(python3 -c "import json;print(json.load(open('/tmp/minio-sts.json'))['Credentials']['SecretAccessKey'])")
SESSION_TOKEN=$(python3 -c "import json;print(json.load(open('/tmp/minio-sts.json'))['Credentials']['SessionToken'])")
EXPIRES_AT=$(python3 -c "import json;print(json.load(open('/tmp/minio-sts.json'))['Credentials']['Expiration'])")
echo "STS expires at: $EXPIRES_AT"
```

4. Validate credentials can access MinIO:

```bash
AWS_ACCESS_KEY_ID="$ACCESS_KEY" \
AWS_SECRET_ACCESS_KEY="$SECRET_KEY" \
AWS_SESSION_TOKEN="$SESSION_TOKEN" \
aws --endpoint-url http://localhost:9000 s3 ls s3://warehouse
```

5. Update these keys in `uc-conf/server.properties`, then restart Unity Catalog:

- `s3.accessKey.0`
- `s3.secretKey.0`
- `s3.sessionToken.0`

```bash
docker compose up -d unitycatalog
```

If STS credentials expire while the stack is running, repeat the steps above and
restart Unity Catalog.

For one-command rotation, use:

```bash
python3 scripts/rotate_uc_sts.py
```

To rerun the same automation through Docker Compose, use:

```bash
docker compose run --rm uc-rotate
docker compose up -d unitycatalog
```

Useful options:

```bash
python3 scripts/rotate_uc_sts.py --no-restart
python3 scripts/rotate_uc_sts.py --no-validate
python3 scripts/rotate_uc_sts.py --duration-seconds 7200 --bucket warehouse
```

## Run Spark SQL against Unity Catalog

```bash
docker compose exec spark /opt/spark/bin/spark-sql -f /opt/spark/scripts/smoke-test.sql
```

The SQL file is mounted from `./scripts/smoke-test.sql` and checks that Spark
can list Unity Catalog catalogs, namespaces and tables, then create, write,
read and drop a Delta table registered in UC.

## Keeping Spark, Delta and Unity Catalog in step

Both the Delta and Unity Catalog Spark connectors are cross-built per Spark
*minor* version, and the artifact name carries that minor:

| Pin in `spark/Dockerfile` | Artifact |
| --- | --- |
| `SPARK_VERSION` / `SPARK_PACKAGE` | `spark-4.2.1-bin-hadoop3-connect` |
| `DELTA_VERSION` + `DELTA_SPARK_PROFILE` | `io.delta:delta-spark_4.2_2.13:4.4.1` |
| `UNITYCATALOG_VERSION` + `UNITYCATALOG_SPARK_PROFILE` | `io.unitycatalog:unitycatalog-spark_4.2_2.13:0.7.0` |

Both profiles must match the Spark minor in use, and the unsuffixed
`delta-spark_2.13` is **not** interchangeable with the cross-build: at 4.2.0 it
still compiled against Spark 4.1.0. Pairing a connector with the wrong Spark
minor is what produced the `NoSuchMethodError` this stack hit on Spark 4.2 up
to UC 0.5.1 — Spark 4.2 added `multipartIdentifier` to `CatalogTable`
(SPARK-52729) and `serdeName` to `CatalogStorageFormat` (SPARK-55645), and a
connector built against 4.1 calls the old signatures:

```
java.lang.NoSuchMethodError: org.apache.spark.sql.catalyst.catalog.CatalogTable.<init>(...)
java.lang.NoSuchMethodError: org.apache.spark.sql.catalyst.catalog.CatalogStorageFormat.copy(...)
```

UC 0.6.0 added `unitycatalog-spark_4.2_2.13` and Delta 4.4.0 added
`delta-spark_4.2_2.13`, so Spark 4.2 is now served by released artifacts on
both sides and UC table access works alongside Delta-by-path:

```python
spark.sql("CREATE EXTERNAL TABLE unity.default.t USING DELTA LOCATION 's3a://warehouse/t'")
spark.table("unity.default.t")
```

Because jars are baked into the image by name rather than resolved through Ivy,
`delta-spark`'s own compile-scope dependencies (`delta-kernel-api`,
`delta-kernel-defaults`, `delta-kernel-unitycatalog`) are listed explicitly in
`spark/Dockerfile` and `download_deps.py`.

**Spark 4.3 is not usable here yet.** Delta's newest release, 4.4.1, publishes
cross-builds up to `delta-spark_4.2_2.13` only, and `delta-spark` on PyPI caps
`pyspark<=4.2.0`. Spark 4.2.x is the ceiling until Delta and UC publish 4.3
profiles.

### Upgrade notes carried from UC 0.5.1

Two UC behaviour changes apply to this stack after the 0.5.1 → 0.7.0 jump:

- **Access tokens expire (0.6.0).** Tokens issued by `/auth/tokens` now expire
  after `server.access-token-timeout` (default `PT24H`). This stack runs with
  `server.authorization=disable` in `uc-conf/server.properties`, so nothing
  exchanges tokens today, but enabling authorization means refreshing them.
- **Dropped managed tables lose their storage (0.7.0).** A background worker
  deletes files after `server.storage-cleanup.initial-delay` (default 7 days).
  `server.managed-table.enabled=false` here and the examples use external
  tables, which are unaffected.

The H2 catalog database under `./metadata/uc-db` is migrated in place —
`uc-conf/hibernate.properties` sets `hibernate.hbm2ddl.auto=update`, so the
0.7.0 server adds what it needs on first start. Back that directory up before
the first run on the new version.

## Spark History Server

This stack enables Spark event logging and runs a dedicated History Server:

- Event logs are written to `./metadata/spark-events`.
- History UI is available at `http://localhost:18080`.

To verify completed applications are visible:

```bash
curl -sS http://localhost:18080/api/v1/applications
```

If any jars or tarballs are missing, re-run `python download_deps.py` before building.
The Spark image bakes in S3A/Hadoop AWS jars, Unity Catalog connector jars, and Delta
Lake jars so Spark SQL does not need runtime Maven resolution.

## Hadoop native library support

The Spark image in `spark/Dockerfile` includes Hadoop native binaries under
`/opt/hadoop/lib/native` from the pre-downloaded archive `./spark/tar/hadoop-3.4.3.tar.gz`
(fetched by `download_deps.py`) and exports `LD_LIBRARY_PATH` so Hadoop can load
`libhadoop.so`.

If you changed the Dockerfile or any baked-in dependency versions, rebuild the `spark` image:

```bash
docker compose build spark
docker compose up -d
```

Then verify from inside the container:

```bash
python3 - <<'PY'
from pyspark.sql import SparkSession
spark = SparkSession.builder.getOrCreate()
jvm = spark.sparkContext._jvm
print("Native loaded:", jvm.org.apache.hadoop.util.NativeCodeLoader.isNativeCodeLoaded())
PY
```

## Run an interactive Spark SQL shell

```bash
docker compose exec spark /opt/spark/bin/spark-sql
```

Then try:

```sql
CREATE TABLE IF NOT EXISTS unity.default.smoke_delta (id INT, note STRING)
USING DELTA
LOCATION '/tmp/uc/smoke_delta';

DELETE FROM unity.default.smoke_delta;

INSERT INTO unity.default.smoke_delta VALUES (1, 'ok');
SELECT * FROM unity.default.smoke_delta;
```

## Stop and clean up

```bash
docker compose down -v
```

This removes containers and networks, but the data under `./metadata`
stays on disk because it is bind-mounted from the host.

If you want to stop the stack without removing containers, use:

```bash
docker compose stop
```

If you want to fully reset the local catalog and Spark cache, delete the host
folders under `./metadata/uc` and `./metadata/ivy`.

After a full reset, if catalogs are empty, create the default namespace objects:

```bash
curl -sS -X POST http://localhost:8080/api/2.1/unity-catalog/catalogs \
	-H 'Content-Type: application/json' \
	-d '{"name":"unity","comment":"Local default catalog","storage_root":"s3://warehouse"}'

curl -sS -X POST http://localhost:8080/api/2.1/unity-catalog/schemas \
	-H 'Content-Type: application/json' \
	-d '{"name":"default","catalog_name":"unity","comment":"Default schema"}'
```

## Work with the stack from VS Code

- Open the repo locally in VS Code and use the browser for the UI on `http://localhost:3000` and the API on `http://localhost:8080`.
- Run `Tasks: Run Task` and use `compose: up`, `compose: down`, `compose: down -v`, `spark: smoke test`, or `ui: logs` from `.vscode/tasks.json`.
- Open `unitycatalog.http` and use the REST Client extension to call the local Unity Catalog API directly from the editor.
- If you want an in-container VS Code session, run `Dev Containers: Reopen in Container`. The `.devcontainer/devcontainer.json` file attaches VS Code to the running `spark` service while starting `unitycatalog` and `ui` alongside it. The default Python interpreter is set to `/opt/envs/spark/bin/python3`, which has all packages (`pyspark`, `ipykernel`, Dagster, etc.) pre-installed. Notebooks must be run inside the devcontainer — the host Python has none of these packages. The Jupyter kernel is registered as `spark` (display name **spark**) to avoid collision with the system `python3` kernel; select it from the kernel picker after reopening in container.

### Devcontainer fails with `ubuntu.sock: no such file or directory` (Windows/WSL2)

**Symptom:** Opening the devcontainer fails with:

```
Error response from daemon: accessing specified distro mount service:
stat /run/guest-services/distro-services/ubuntu.sock: no such file or directory
```

**Cause:** Docker Desktop's WSL integration service inside the Ubuntu distro is
not running or was not properly initialized.

**Fix:** Re-enable the WSL integration for Ubuntu from Docker Desktop:

1. Open **Docker Desktop → Settings → Resources → WSL Integration**
2. Toggle **Ubuntu** off → click **Apply & Restart**
3. Wait for Docker Desktop to restart fully (whale icon in tray stops animating)
4. Toggle **Ubuntu** back on → **Apply & Restart** again

Then retry **Dev Containers: Reopen in Container**.

## Notes

- This setup is for local experimentation, not production.
- The Spark image is built from `eclipse-temurin:21-resolute` (Ubuntu 26.04, Java 21) with Python 3.14 installed from Ubuntu's native repositories. It runs pip installs as the unprivileged `spark` user (uid 185) via a `/opt/envs/spark` virtualenv. At runtime, all services run as `user: "0:0"` because they write to bind-mounted host directories (`./metadata`, `./workspace`) that are owned by the host user and not accessible to uid 185. The `dagster-webserver` and `dagster-daemon` services additionally require root for Docker socket access.
- `uc-conf/` is mounted over the Unity Catalog image's `etc/conf`, which hides the files shipped there. `hibernate.properties`, `cli.log4j2.properties` and `server.log4j2.properties` are therefore tracked in this repo and must stay present — without `hibernate.properties`, Unity Catalog silently falls back to an in-memory H2 database and loses every catalog on restart. The rest of `uc-conf/` is git-ignored because `server.properties` receives rotated STS credentials.
- `pandas` is pinned below 3.0 in `spark/Dockerfile`. PySpark 4.2.1 does not yet fully support pandas 3.x and warns on the Arrow paths (`toPandas`, `createDataFrame`, pandas UDFs, pandas-on-Spark).
- For a production-like setup, replace the shared local path with S3/ADLS/GCS and configure Unity Catalog storage credentials and external locations.
- Notebooks in `workspace/notebooks/` are git-ignored except for `intro.ipynb`. Other `.ipynb` files can be used locally but are not tracked.

## Services

- `minio`: S3-compatible object storage on port `9000`, console on `9001`. Built from source; see [Images built from source](#images-built-from-source).
- `minio-setup`: A one-shot helper that creates the `warehouse` bucket. Idempotent, and fails loudly if MinIO is unreachable or credentials are wrong.
- `uc-rotate`: A one-shot helper that refreshes MinIO STS credentials in `uc-conf/server.properties` before Unity Catalog starts.
- `unitycatalog`: The open source Unity Catalog server (v0.7.0) running on port `8080`. Built from source. Waits for both `uc-rotate` and `minio-setup` to complete.
- `ui`: The Unity Catalog UI running on port `3000`. Built from source.
- `postgres`: Backing store for Dagster run history and event logs.
- `spark`: The PySpark 4.2.1 execution environment running a Spark Connect server on port `15002`.
- `spark-history`: Dedicated Spark History Server running on port `18080` for event log visualization.
- `dagster-webserver`: Dagster web UI running on port `3001` serving the control plane.
- `dagster-daemon`: Dagster daemon process handling schedules, sensors, and run queue coordination.
- `dagster-user-code`: Dagster gRPC code server on port `4000` hosting user-defined assets and jobs.

## Orchestration (Dagster & Spark Connect)

This project uses **Dagster** to schedule and orchestrate Spark jobs following the OSS Dagster Docker deployment architecture. Instead of running heavy JVM PySpark workloads inside the Dagster orchestrator, we employ **Spark Connect** to enforce separation of concerns:

### Dagster Architecture

The Dagster deployment is split into three long-running services aligned with Dagster OSS best practices:

1. **Webserver** (`dagster-webserver`): Serves the UI and GraphQL API on port `3001`.
   - Loads code locations from the gRPC code server.
   - Receives runs submitted by users.

2. **Daemon** (`dagster-daemon`): Processes schedules, sensors, and the run queue.
   - Dequeues runs from Postgres and launches them via DockerRunLauncher.
   - Can access Docker socket to spawn isolated run containers.
   - Mounts host Docker socket: `/var/run/docker.sock:/var/run/docker.sock`.

3. **User Code Server** (`dagster-user-code`): gRPC server on port `4000` hosting asset definitions.
   - Runs the `dagster_workspace` package containing assets, jobs, and schedules.
   - Accessible over the network to webserver and daemon.

### Run Execution

- **Queued coordinator** is enabled in `workspace/dagster/dagster.yaml`:
  - Runs submitted from the UI are enqueued in Postgres.
  - Daemon dequeues and launches them.

- **DockerRunLauncher** is configured:
  - Each submitted run spawns a dedicated ephemeral container using the `dagster-user-code` image.
  - Run containers share the Spark, MinIO, and Unity Catalog access paths via bind mounts.
  - Logs are persisted in Postgres for UI inspection.

### Asset Execution

When assets materialize (via schedule or manual trigger):

1. Daemon dequeues the run.
2. Daemon launches a run container with `dagster_workspace.definitions`.
3. Asset code executes in the run container.
4. Asset code initializes a remote Spark session: `SparkSession.builder.remote("sc://spark:15002").getOrCreate()`.
5. Spark operations execute in the `spark` container with full Unity Catalog access.
6. Results persist to MinIO and catalog metadata updates to Unity Catalog.

### Configuration

The Dagster stack is configured via `workspace/dagster/`:

- `pyproject.toml`: Pinned Dagster 1.13.17 + companions on the 0.29.17 line (dagster-postgres, dagster-docker).
- `dagster.yaml`: Instance configuration with Postgres storage, QueuedRunCoordinator, and DockerRunLauncher.
- `workspace.yaml`: Points webserver/daemon to gRPC code server.
- `dagster_workspace/definitions.py`: Exports asset definitions, jobs, and schedules.

To use the Dagster UI, visit `http://localhost:3001`.
