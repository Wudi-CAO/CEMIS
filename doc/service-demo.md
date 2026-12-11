# CEMIS service demo

The [main README](../README.md) includes a local example that runs a Beijing 2021 power calculation through the API and a worker. Run the commands in this guide from the repository root. The demo uses SQLite by default. Use a trusted development machine for the service, which listens on all network interfaces by default.

## Interfaces

| Interface | Demo functions |
| --- | --- |
| `/api/datacenter` (DaaS) | Register, list and preview datasets. Seed the [catalogue](../data/datasets_catalog.json) with `POST /api/datacenter/datasets/seed`. |
| `/api/computing` (CaaS) | List sectors, queue a calculation, and query its status, log and result paths. A separate worker executes queued jobs. |
| `/api/chaincode` | Create, submit and look up transactions in the demo database. The [Fabric contract source](../src/chaincode/) is available separately. |

**Grid inputs.** The default grid job reads the [sample manifest](../data/beijing2021_grid/sample_inputs.json). To grid a particular set of service results, prepare a manifest that points to those files and pass it as the grid job’s `inputs` parameter. Relative sector paths in the manifest are resolved from the manifest directory.

**Road transport inputs.** The [2020 transport data](../data/beijing2020_demo/) and the MOVES API’s preset factors are demonstration resources. The 2021 road calculation uses the localized MOVES factors in the [Beijing case inputs](../data/beijing2021_roads/).

## Python SDK

The [SDK](../src/application/cemis.sdk.py) can submit a job and wait for completion. With the API and worker running, execute the example from the repository root.

```python
import importlib.util
import sys
from pathlib import Path

app_dir = Path("src/application").resolve()
sys.path.insert(0, str(app_dir))
spec = importlib.util.spec_from_file_location("cemis_sdk", app_dir / "cemis.sdk.py")
cemis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cemis)

calc = cemis.CaaS.Calc()
task_id = calc.run("power")
task = calc.wait(task_id, timeout=600)
print(task["status"], task["result_paths"])
```

The SDK also exposes the dataset catalogue through `cemis.DaaS.Dataset()` and the demo ledger through `cemis.DaaS.Chain.contract`. Service addresses can be set in the environment as described in [the SDK configuration](../src/application/config.py).

## Storage and optional services

SQLite stores demo jobs, datasets and transactions. To use a separate SQLite file, set `CEMIS_DB_SQLITE_PATH` to the same path for the API and worker. MySQL/MariaDB configuration is available in [the storage configuration](../src/cloud/config.py) and [the initialization script](../src/cloud/run/init_mysql_store.py).

The default worker polls the job queue. Optional MQTT notifications and the PDF question-answering service have [additional dependencies](../requirements-extra.txt). See the [PDF service guide](../src/cloud/services/llm/README.md) for its setup.

## Tests

Run the SQLite regression tests from PowerShell.

```powershell
.\scripts\run_offline_tests.ps1
```

With the API and worker running, the following command exercises the dataset and calculation interfaces, including the eight sector jobs and the sample grid job.

```powershell
python tests/test_caas_daas.py --base-url http://127.0.0.1:5000
```

For multi-process checks, see the [stack launcher](../scripts/run_stack.ps1), [stop script](../scripts/stop_stack.ps1) and [test scripts](../tests/).
