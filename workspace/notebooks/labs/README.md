# Labs

Hands-on labs for the [Spark learning path](../../../../notes/docs/learning-path-v2.md).
Each lab is one topic's Milestone made runnable against this stack.

## Running one

1. Start the stack: `docker compose up -d` from the repo root.
2. Run the notebook inside the `dagster-user-code` container — it has PySpark
   4.2.1 and mounts this repo's `workspace/` at `/workspace`. Either attach a
   Jupyter kernel to that container, or execute cells with
   `docker exec -w /workspace/notebooks/labs dagster-user-code ...`. The host
   has no PySpark installed, so running a lab there requires
   `pip install pyspark==4.2.1` first.
3. Watch the Spark UI at <http://localhost:4040> when a step says to.

`_labkit.session()` connects over Spark Connect — `sc://localhost:15002` from
the host, `sc://spark:15002` inside a container, `SPARK_REMOTE` overrides both.
With the stack down it falls back to `local[*]`; the lab says what that costs.

## Data

Datasets are declared in `datasets.yaml` and fetched on first use into
`../../data/<name>/`. Nothing is committed — the repo holds the manifest, not
the bytes. Offline, `fetch()` raises and names a substitute already on disk.

## Expectations, not assertions

Labs state what you should see in prose — "roughly N partitions here" — and never
assert it. Real datasets get republished; a lab that fails because a publisher
added a month teaches nothing.

## Tests

`python -m pytest tests/ -v` covers `_labkit` only. The notebooks are not tested;
they are read and run.
