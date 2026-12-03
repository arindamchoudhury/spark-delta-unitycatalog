# Modern Data Engineering Local Architecture

This project provides a robust, containerized, and production-like sandbox environment for modern Data Engineering. The architecture closely replicates what you would build in a hyperscale cloud environment (like Databricks, AWS, Azure, or GCP).

---

## 1. Current Architecture Components

The environment currently contains the following core pillars of a modern data stack:

*   **Execution Engine (Apache Spark):** 
    *   Powered by a dedicated Spark container executing Python scripts via the **Spark Connect** protocol. This enforces separation between the scheduler and the executor, matching real-world distributed execution.
*   **Storage Format (Delta Lake):** 
    *   Data is stored using open-source Delta Lake, ensuring ACID transactions, time travel, and scalable metadata handling.
*   **Data Catalog & Governance (Unity Catalog):** 
    *   A central metastore and governance layer. Unity Catalog manages the tables and namespaces, so Spark queries can reference `unity.default.table_name` rather than direct file paths. Includes a dedicated web UI.
    *   **Version pairing matters:** the UC and Delta Spark connectors are both cross-built per Spark minor (`unitycatalog-spark_4.2_2.13`, `delta-spark_4.2_2.13`), and the profile has to match the Spark minor in use or table resolution fails with `NoSuchMethodError`. See "Keeping Spark, Delta and Unity Catalog in step" in `README.md`.
*   **Orchestration & Scheduling (Dagster):** 
    *   A modern, data-aware orchestrator. It executes asset-based DAGs and schedules workloads.
    *   Backed by **PostgreSQL**, ensuring robust run histories, event logs, and scheduler tracking.
*   **Notebook Execution (Papermill/Dagstermill):** 
    *   Jupyter notebooks can be written interactively and then scheduled directly as production assets using the Dagstermill integration.

---

## 2. Architecture Roadmap and Enhancements

The current setup is already strong for local PySpark/Delta development. This section tracks what is complete and what can still be added for a closer hyperscale-cloud operating model.

### 2.1 Object Storage Layer (MinIO / S3 Simulation) (COMPLETED BASELINE)
*   **Current State:** MinIO is fully integrated for local S3-compatible storage. Spark + Delta operate end-to-end against `s3://warehouse` (verified read, write and DML by path). Unity Catalog serves metadata, and table resolution works again now that UC 0.6.0+ and Delta 4.4.0+ publish Spark 4.2 cross-builds — see "Keeping Spark, Delta and Unity Catalog in step" in `README.md`.
*   **What Changed:**
    1. Spark image now bakes required S3A/AWS, Unity Catalog, and Delta jars, avoiding runtime dependency resolution and classloader conflicts.
    2. Unity Catalog is configured via `uc-conf/server.properties` and mounted as a directory to `/home/unitycatalog/etc/conf`.
    3. Temporary credentials are successfully vended from Unity Catalog (`/temporary-path-credentials`) for MinIO-backed paths.
    4. Docker Compose now runs a one-shot `uc-rotate` service before `unitycatalog`, so fresh MinIO STS credentials are written into `uc-conf/server.properties` during stack startup.
*   **Operational Notes:**
    1. STS credentials are temporary, but compose startup now rotates them automatically before Unity Catalog comes up.
    2. Unity Catalog metadata now persists across container recreates: its H2 database is bind-mounted to `./metadata/uc-db`, seeded from the image so the shipped `unity` catalog and `default` schema are present. Delete that directory to reset the catalog.
    3. `scripts/rotate_uc_sts.py` remains the underlying rotation entrypoint and can still be run manually when the stack is already up.

### 2.1.1 Dagster Development Runtime
*   **Current State:** The `dagster` service starts from the local `uv` environment in `workspace/dagster` and exposes the Dagster UI on port `3001`.
*   **Implementation Notes:**
    1. `workspace/dagster/pyproject.toml` declares a plain Python project whose code location root is `dagster_workspace`.
    2. The Dagster definitions live in the native package layout under `workspace/dagster/dagster_workspace/definitions.py` and `workspace/dagster/dagster_workspace/defs/`.
    3. Compose runs `uv sync` before `dg dev` (implemented as a lightweight shim to `uv run dagster dev`), so the service uses a pinned local `.venv` rather than the ambient container packages.
    4. The local project environment pins Dagster `1.13.17` with companion libraries on the `0.29.17` line and no longer depends on the older `dagster-components` compatibility path.

### 2.2 Interactive Notebook Server (JupyterLab)
*   **Current State:** Notebooks are scheduled in the background via Papermill, but must be authored in an external IDE (like VS Code).
*   **The Improvement:** Add a dedicated `jupyterlab` container service (using the same underlying PySpark image) bound to a local port (e.g., `8888`).
*   **Why do it?** It provides a persistent, dedicated web UI for interactive data exploration, visualization, and rapid prototyping against the Unity Catalog before converting code into Dagster assets.

### 2.3 Spark History Server
*   **Current State:** Live Spark UI ports (`4040`/`4041`/`4042`) are application-scoped and ephemeral. If one Spark app already occupies `4040`, the next app attempts `4041`; ports close when those apps finish.
*   **The Improvement:** Configure Spark to log events to a mounted directory (`spark.eventLog.enabled=true`) and spin up a separate **Spark History Server** container to serve the UI for completed jobs.
*   **Why do it?** Crucial for debugging performance bottlenecks, analyzing DAG execution plans, and understanding memory spillage on jobs that have already finished running.
*   **Implementation Notes (Suggested):**
    1. Enable event logging in Spark config:
       - `spark.eventLog.enabled=true`
       - `spark.eventLog.dir=file:/tmp/spark-events`
    2. Add a host bind mount for persistent event logs (for example `./metadata/spark-events:/tmp/spark-events`) to the `spark` service.
    3. Add a `spark-history` service in `docker-compose.yml` using the same Spark image and start command:
       - `/opt/spark/sbin/start-history-server.sh`
       - `SPARK_HISTORY_OPTS=-Dspark.history.fs.logDirectory=file:/tmp/spark-events`
       - publish port `18080:18080`
       - mount the same `./metadata/spark-events` path.
    4. Keep this service independent from active apps so UI remains available even after jobs complete.
*   **Validation Steps:**
    1. Run a Spark job (for example the smoke test) so event logs are written.
    2. Open `http://localhost:18080` and verify the completed application is listed.
    3. Confirm you can open SQL, stages, and executor tabs after the app exits.