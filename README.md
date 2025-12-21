# CEMIS

![License](https://img.shields.io/badge/license-Apache%202.0%20with%20Commons%20Clause-red)

This project is made available under the Apache License 2.0 with Commons Clause.
It is intended for personal learning, research, and non-commercial use only.

## Project Overview

This repository provides a prototype implementation of the **Community Emission Modeling Information System (CEMIS)**, which is is a modular information system designed to support transparent and traceable urban $CO_2$ emission inventory compilation at the city or community scale. The system adopts a microservice-oriented architecture, in which core functions interact through standardized APIs.

CEMIS integrates **Data as a Service (DaaS)** for managing heterogeneous input datasets (e.g., activity data, emission factors, and spatial–temporal proxies) and **Computing as a Service (CaaS)** for executing sectoral emission models in a scalable cloud environment. Emission inventories are compiled programmatically by linking input data, emission models, and outputs within a unified workflow.

This programmatic design enables emission calculations to be modular, reproducible, and traceable. Both the emission logic and resulting data products are systematically managed, allowing inventory results to be traced back to their underlying data sources and computational steps.

## Key Features

- **Data as a Service (DaaS)**  
  Centralized management of heterogeneous emission-related datasets, including activity data, emission factors, and spatial–temporal proxy data.  
  Supports data ingestion, metadata organization, versioning, and structured access for downstream modeling.

- **Computing as a Service (CaaS)**  
  Cloud-based execution of sectoral emission models through standardized interfaces, enabling scalable and reproducible emission calculations across sectors.

- **Programmatic Emission Inventory Compilation**  
  Emission inventories are generated through modular code workflows that explicitly link input data, emission models, and outputs, ensuring transparency and traceability.

- **Spatial–Temporal Disaggregation Support**  
  Integration of fine-scale spatial units (e.g., road segments, buildings, point sources) and temporal proxies to support high-resolution emission mapping.

- **LLM Integration Service**: PDF content parsing agent service supporting interaction with large models through MCP protocol.

- **Blockchain Support**: Asset transfer logic implementation based on Node.js for potential carbon credit tokenization.

- **Logging & Remote Tools**: Generic logging, remote execution support.

## The Beijing demonstration case
![fig1](doc/fig1.png)
Fig. 1. Spatial distribution of sectoral CO2 emissions in Beijing for 2021. (a) Power and industrial processing, (b) heating, (c) industrial energy, (d) buildings, (e) transportation, and (f) agriculture. Panels (g) and (h) show enlarged views for buildings and transportation emissions, respectively.
![fig2](doc/fig2.png)
Fig. 2. Spatial distribution of gridded CO2 emissions in Beijing for 2021 from (a) CEMIS, (b) ODIAC, and (c) EDGAR, alongside (d) elevation from SRTM 90 m data.
## Components Interaction

- User requests → Web services launched by `api_server.py` → Call specific algorithms in `services/calc/emi` → Access data via `services/data` → Results returned or processed asynchronously
- Worker processes (e.g., `calc_road_emi_worker.py`) triggered by timers/events to execute batch calculations
- `chaincode` directory contains independent Node.js project deployable to Hyperledger Fabric network, loosely coupled with main system

## Technology Stack

- **Backend**: Python 3.7+, Node.js (for chaincode)
- **Web Framework**: Flask
- **Database**: MySQL (via mysql-connector-python)
- **Message Queue**: RabbitMQ (via pika)
- **Data Processing**: NumPy, Pandas, Xarray, GeoPandas
- **Network Communication**: Requests library for REST API calls

## Dependencies

All Python dependencies are listed in [requirements.txt](requirements.txt):

- requests>=2.25.0 - HTTP library for API calls
- urllib3>=1.26.0 - HTTP library used by requests
- numpy>=1.20.0 - Numerical computing
- pandas>=1.3.0 - Data manipulation and analysis
- mysql-connector-python>=8.0.0 - MySQL database connector
- xarray>=0.18.0 - N-dimensional labeled arrays and datasets
- flask>=2.0.0 - Web framework
- geopandas>=0.9.0 - Geographic data processing
- shapely>=1.7.0 - Geometric operations
- pika>=1.2.0 - RabbitMQ client library

## Development Setup

1. Clone the repository:
   ```bash
   git clone https://github.com/Wudi-CAO/CEMIS.git
   cd CEMIS
   ```

2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

## Running the System

- Start API service: `python src/cloud/run/api_server.py`
- Start calculation workers:
  - Agriculture: `python src/cloud/run/calc_agriculture_emi_worker.py`
  - Aviation: `python src/cloud/run/calc_aviation_emi_worker.py`
  - Buildings: `python src/cloud/run/calc_buildings_emi_worker.py`
  - Heating: `python src/cloud/run/calc_heating_emi_worker.py`
  - Industry: `python src/cloud/run/calc_industry_emi_worker.py`
  - Road: `python src/cloud/run/calc_road_emi_worker.py`

## Deployment

- Recommended deployment uses Gunicorn + Flask/Nginx for `api_server.py`
- Workers can be run via Celery or directly in the background
- Chaincode must be deployed to a Hyperledger Fabric network

## License

This project is licensed under the Apache License 2.0 with Commons Clause - see the [LICENSE](LICENSE) file for details.
Non-commercial use only.