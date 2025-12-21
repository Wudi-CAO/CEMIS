# CEMIS

![License](https://img.shields.io/badge/license-Apache%202.0%20with%20Commons%20Clause-red)

This project is made available under the Apache License 2.0 with Commons Clause.
It is intended for personal learning, research, and non-commercial use only.

## Project Overview

CEMIS (Carbon and Environmental Modeling and Information System) is a comprehensive system for calculating greenhouse gas and pollutant emissions from mobile sources (such as road vehicles) and stationary sources (such as buildings, agriculture, aviation). It provides capabilities for emission estimation, data processing, and blockchain integration for carbon credit management or data ownership verification.

The system is designed with a modular architecture separating application layer, service layer, data layer, and utilities. It supports distributed task execution and offers both API services and worker processes for computation-intensive tasks.

## Key Features

- **Emission Calculation Services**:
  - Road hourly emission index (EI), traffic flow, average speed, emission factors calculation
  - Multi-sector greenhouse gas emission modeling (buildings, industry, agriculture, aviation, heating, etc.)
- **Mobile Source Analysis**: Average speed segmentation statistics, traffic flow modeling
- **Data Processing & Access**: HDFS data read/write, dataset management, table structure encapsulation
- **LLM Integration Service**: PDF content parsing agent service supporting interaction with large models through MCP protocol
- **Blockchain Support**: Asset transfer logic implementation based on Node.js for potential carbon credit tokenization
- **Logging & Remote Tools**: Generic logging, remote execution support

## Directory Structure

```
src/
├── application/                  # Application for cloud environment
│   ├── main.py                   # Main application entry point
│   └── cemis.sdk.py              # CEMIS SDK
├── chaincode/                    # Hyperledger Fabric chaincode for blockchain integration
└── cloud/                        # Cloud services and backend components
    ├── config.py                 # Cloud service configuration
    ├── console/                  # Console application for cloud environment
    │   ├── src/                  # Console source code
    │   │   ├── emi/              # Emission calculation modules
    │   │   └── moves/            # MOVES-related modules
    ├── run/                      # Core service implementations
    │   ├── api_server.py         # Web API server launcher
    │   └── calc_*_emi_worker.py  # Sector-specific emission calculation workers    
    ├── services/                 # Core service implementations
    │   ├── calc/                 # Calculation services
    │   │   ├── emi/              # Emission calculation algorithms
    │   │   └── moves/            # MOVES-related calculations
    │   └── data/                 # Data access services
    ├── utils/                    # Utility modules
    └── webapi/                   # Web API implementations

```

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
   git clone https://github.com/Cao882/CEMIS.git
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