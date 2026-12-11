# CEMIS

The **Community Emission Modeling Information System (CEMIS)** is a modular system for compiling transparent, traceable urban CO₂ inventories. It exposes inventory data and emission calculations through two services that can be accessed via REST APIs or a Python SDK.

- **Data as a Service (DaaS)** provides a catalogue where users can register datasets, inspect their metadata and preview records. In the Beijing power example, the catalogue identifies the fuel consumption and plant capacity files used in the calculation.
- **Computing as a Service (CaaS)** accepts sector and gridding jobs through a common interface. A worker runs the requested model, and the job ID lets the user inspect its status, execution log and output paths.

The prototype also includes a [PDF assistant](src/cloud/services/llm/README.md) for extracting text and tables from source documents, a local ledger demo for recording and looking up transactions, and [Hyperledger Fabric contract code](src/chaincode/).

The **Beijing 2021 case study** applies CEMIS to eight emission sectors and combines their results on a 500 m grid. The service example below demonstrates the power sector. The command-line examples use the same calculation modules for all eight sectors.

## Installation

Run the commands from the repository root. The Beijing calculations were tested with Python 3.11.10 and can be run directly from the command line, independently of the optional services.

```bash
conda env create -f environment.yml
conda activate cemis
```

Alternatively, install the dependencies in a Python environment with `python -m pip install -r requirements.txt`.

## Try DaaS and CaaS with the Beijing power sector

To try the service on your workstation, open two PowerShell terminals at the repository root with the same Python environment active.

```powershell
# Terminal 1
.\run_api.ps1 -Port 5000
```

```powershell
# Terminal 2
.\run_worker.ps1 -WorkerId demo -Concurrency 1
```

From a third PowerShell terminal, load the bundled catalogue into DaaS and look up the fuel and plant datasets.

```powershell
$data = 'http://127.0.0.1:5000/api/datacenter/datasets'
Invoke-RestMethod -Method Post -Uri "$data/seed" | Out-Null
(Invoke-RestMethod -Uri "$data/power_fuels_beijing2021").dataset | Select-Object name, path_or_table
(Invoke-RestMethod -Uri "$data/power_plants_beijing2021").dataset | Select-Object name, path_or_table
```

Submit the power calculation to CaaS. Its default inputs are the two files identified above.

```powershell
$base = 'http://127.0.0.1:5000/api/computing'
$job = Invoke-RestMethod -Method Post -Uri "$base/calc/power" -ContentType 'application/json' -Body '{}'
(Invoke-RestMethod -Uri "$base/task/$($job.task_id)").task | Select-Object status, result_paths
```

Repeat the last command until the status is `completed`, then open the file listed in `result_paths`. See the [service demo guide](doc/service-demo.md) for the SDK, storage options and tests.

## Generate the sample grid

The [grid input manifest](data/beijing2021_grid/sample_inputs.json) points to the eight sector files supplied in [output/](output/). To combine them, run

```bash
python -m src.cloud.services.calc.emi.grid_GHG --template data/beijing2021_grid/city_mask_500m.tif --inputs data/beijing2021_grid/sample_inputs.json --output-dir output/beijing2021_grid_sample
```

Open `output/beijing2021_grid_sample/total_500m_2021.tif` in a GIS. Each cell contains annual emissions in tonnes of CO₂. The **sample grid sums to 45,180,071.106 t CO₂** within the Beijing boundary mask. The same directory contains the sector grids and `grid_audit.json`.

The sample grid combines five complete sector results with spatial samples for buildings, agricultural fuel use and road transport. The **full Beijing 2021 inventory totals 80.25 Mt CO₂**.

## Recalculate the eight sectors

Each command below writes its result to the path used by the grid input manifest. The first five commands use prepared inputs covering the full Beijing case for those sectors. The last three cover about 10% of the corresponding buildings, agricultural parcels or road segments **by feature count**. After recalculating the sectors, repeat the grid command with a fresh destination such as `--output-dir output/beijing2021_grid_recalculated`.

### Aviation

Use aircraft movements and fleet data to estimate landing and takeoff emissions at both airports.

```bash
python -m src.cloud.services.calc.emi.aviation_GHG --fleet data/beijing2021_aviation/fleet.csv --movements data/beijing2021_aviation/movements.csv --output output/beijing2021_aviation.csv
```

### Thermal power

Allocate annual fuel combustion emissions to power plants by capacity.

```bash
python -m src.cloud.services.calc.emi.power_GHG --fuels data/beijing2021_power/fuels.csv --plants data/beijing2021_power/plants.csv --output output/beijing2021_power.csv
```

### Heating

Calculate annual fuel combustion emissions and allocate them to heating sources using the prepared spatial inputs.

```bash
python -m src.cloud.services.calc.emi.heating_GHG --fuels data/beijing2021_heating/fuels.csv --boilers data/beijing2021_heating/boilers.csv --parcels data/beijing2021_heating/heating_parcels.gpkg --output output/beijing2021_heating.csv
```

### Industrial energy use

Calculate annual fuel emissions and allocate them to industrial parcels and enterprise locations.

```bash
python -m src.cloud.services.calc.emi.industrial_energy_GHG --fuels data/beijing2021_industrial_energy/fuels.csv --parcels data/beijing2021_industrial_energy/parcels.csv --enterprises data/beijing2021_industrial_energy/enterprises.csv --output output/beijing2021_industrial_energy.csv
```

### Industrial processes

Estimate emissions by product and allocate them to production sites.

```bash
python -m src.cloud.services.calc.emi.industrial_process_GHG --activities data/beijing2021_industrial_process/activities.csv --sites data/beijing2021_industrial_process/sites.csv --output output/beijing2021_industrial_process.csv
```

### Buildings

Allocate emissions to the sampled buildings using citywide normalization parameters.

```bash
python -m src.cloud.services.calc.emi.buildings_GHG_space --fuels data/beijing2021_buildings/fuels.csv --buildings data/beijing2021_buildings/buildings_sample.gpkg --normalization data/beijing2021_buildings/normalization.json --output output/beijing2021_buildings_sample.gpkg
```

### Agriculture, forestry, livestock and fisheries

Allocate direct fossil fuel emissions to the sampled parcels using the citywide agricultural land area.

```bash
python -m src.cloud.services.calc.emi.agriculture_GHG_space --fuels data/beijing2021_agriculture/fuels.csv --land data/beijing2021_agriculture/sample_farmland.gpkg --normalization data/beijing2021_agriculture/normalization.json --output output/beijing2021_agriculture_sample.gpkg
```

### Road transport

Use the case study’s typical-day speeds, vehicle shares and localized MOVES emission factors for the sampled road segments.

```bash
python -m src.cloud.services.calc.emi.roads_GHG --input-dir data/beijing2021_roads --output output/beijing2021_roads_sample.gpkg
```

## Data and code availability

The [data directory](data/) contains the prepared inputs for the commands above. A versioned Zenodo release is planned for the code snapshot, full Beijing results and temporal allocation factors.

## License

See [LICENSE](LICENSE) for the software terms, including the commercial-use restriction.
