import json
from pathlib import Path

cells = []

def md(text):
    cells.append({"cell_type": "markdown", "metadata": {}, "source": text.splitlines(keepends=True)})

def code(text):
    cells.append({"cell_type": "code", "execution_count": None, "metadata": {},
                  "outputs": [], "source": text.splitlines(keepends=True)})

md("""# Lab 01 — Reading and writing

**Topic:** [B10 — Reading and Writing Data](../../../../notes/docs/learning-path-v2.md)

**What you will observe.** That the number of partitions a read produces is decided
by file layout and one config, not by the size of the data; and that the number of
files a write produces is decided by the partition count you hand it.

**You need:** the stack running (`docker compose up -d`). Runtime about 10 minutes.
Data: one month of NYC taxi parquet, roughly 50 MB. The scale-up step at the end
fetches six months.
""")

code("""import sys
sys.path.insert(0, ".")
from _labkit import session, fetch, partition_sizes

spark = session("lab01-reading-writing")
""")

code("""data = fetch("nyc_taxi_yellow")   # idempotent: prints what it did
sorted(p.name for p in data.glob("*"))
""")

md("""## 1. One file in, how many partitions out?

Before running the next cell, predict the partition count. The file is ~50 MB and
`spark.sql.files.maxPartitionBytes` defaults to 128 MB.
""")

code("""df = spark.read.parquet(str(data))
print("partitions:", len(partition_sizes(df.select("VendorID"))))
print("rows:", df.count())
print("maxPartitionBytes:", spark.conf.get("spark.sql.files.maxPartitionBytes"))
""")

md("""Roughly one partition per 128 MB of *file* — so a single 50 MB file gives one,
regardless of how many rows it holds. Now lower the threshold and read again.
""")

code("""spark.conf.set("spark.sql.files.maxPartitionBytes", "8m")
df_split = spark.read.parquet(str(data))
print("partitions now:", len(partition_sizes(df_split.select("VendorID"))))
spark.conf.set("spark.sql.files.maxPartitionBytes", "128m")
""")

md("""## 2. How many files does a write produce?

One per partition of the DataFrame being written — not one per input file, and not
one per executor. Watch the file count follow the partition count.
""")

code("""out = "/workspace/data/_lab01_out"

df.repartition(4).write.mode("overwrite").parquet(out + "/four")
df.coalesce(1).write.mode("overwrite").parquet(out + "/one")

from pathlib import Path
for name in ("four", "one"):
    files = [p for p in Path(out + "/" + name).glob("*.parquet")]
    print(f"{name}: {len(files)} data file(s)")
""")

md("""## 3. Look at the UI

Open <http://localhost:4040>, find the two write jobs, and read the task count for
each. Four tasks wrote four files; one task wrote one — and that one task read the
whole month by itself, which is the cost `coalesce(1)` hides.

## Scale it up (optional)

`fetch("nyc_taxi_yellow", scale="full")` pulls six months. Re-run section 1 and
watch the partition count follow total *file* size rather than row count.

## Teardown
""")

code("""import shutil
shutil.rmtree("/workspace/data/_lab01_out", ignore_errors=True)
print("removed lab output; the fetched dataset stays for the other labs")
""")

nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3",
      "language": "python", "name": "python3"}, "language_info": {"name": "python"}},
      "nbformat": 4, "nbformat_minor": 5}
Path("01-reading-writing.ipynb").write_text(json.dumps(nb, indent=1), encoding="utf-8")
print("written")
