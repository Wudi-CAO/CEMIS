#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import logging
import os
import json

import pandas as pd
from flask import Blueprint, jsonify, request
import requests

from services.data.datafile import data_file_manager
from services.data.datatable import data_table_manager
from services.data.local_catalog import dataset_catalog
from services.store import DatasetRepository

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create blueprint
datacenter_bp = Blueprint('datacenter', __name__)

# PDF MCP service address configuration
PDF_MCP_SERVICE_URL = os.environ.get('PDF_MCP_SERVICE_URL', 'http://localhost:8081')

_seeded = False


def dataset_store():
    """Dataset metadata store, the single source of truth for DaaS.

    Metadata used to be written both to a JSON file catalog and to a MySQL table,
    which could disagree and made an API process answer from its own file copy.
    The store now holds every registration; the shipped file catalog is only used
    to seed an empty database once per process.
    """
    global _seeded
    store = DatasetRepository()
    if not _seeded:
        _seeded = True
        try:
            if store.count() == 0:
                store.seed_from_catalog(dataset_catalog.list_datasets())
        except Exception as e:  # pragma: no cover - store specific
            logger.warning("Could not seed the dataset store: %s", e)
    return store


def resolve_data_path(path_or_table):
    """Absolute path of a dataset file, relative to the repository when needed."""
    return dataset_catalog.resolve_path(path_or_table)


#: static routes under /datasets, which a dataset name would otherwise shadow
_RESERVED_DATASET_NAMES = ('stats', 'seed')


def call_pdf_mcp_service(tool_name, params):
    """
    Call PDF MCP service
    
    Args:
        tool_name (str): Tool name
        params (dict): Tool parameters
        
    Returns:
        dict: Service response result
    """
    try:
        logger.info(f"Calling PDF MCP service tool: {tool_name} with params: {params}")
        
        # Construct MCP protocol request data
        mcp_request = {
            "method": "call_tool",
            "params": {
                "name": tool_name,
                "arguments": params
            }
        }
        
        # Send POST request to PDF MCP service
        response = requests.post(
            f"{PDF_MCP_SERVICE_URL}/messages/",
            json=mcp_request,
            headers={'Content-Type': 'application/json'},
            timeout=30  # Add timeout to prevent hanging
        )
        
        logger.info(f"MCP service response status code: {response.status_code}")
        
        if response.status_code == 200:
            result = {"success": True, "data": response.json()}
            logger.info(f"Successfully called PDF MCP tool: {tool_name}")
            return result
        else:
            error_msg = f"Service call failed with status code: {response.status_code}, response: {response.text}"
            logger.error(error_msg)
            return {"success": False, "error": error_msg}
            
    except requests.exceptions.Timeout:
        error_msg = f"Timeout calling PDF MCP service for tool: {tool_name}"
        logger.error(error_msg)
        return {"success": False, "error": error_msg}
    except requests.exceptions.ConnectionError:
        error_msg = f"Connection error calling PDF MCP service for tool: {tool_name}"
        logger.error(error_msg)
        return {"success": False, "error": error_msg}
    except Exception as e:
        error_msg = f"Error calling PDF MCP service tool {tool_name}: {str(e)}"
        logger.error(error_msg)
        return {"success": False, "error": error_msg}


@datacenter_bp.route('/pdf/analyze', methods=['POST'])
def analyze_pdf():
    """
    Analyze PDF document structure
    """
    try:
        logger.info("PDF analysis request received")
        
        # Get request parameters
        data = request.get_json()
        if not data:
            logger.warning("No JSON data provided in PDF analysis request")
            return jsonify({"error": "No JSON data provided"}), 400
            
        file_path = data.get('file_path')
        
        if not file_path:
            logger.warning("Missing file_path parameter in PDF analysis request")
            return jsonify({"error": "Missing file_path parameter"}), 400
            
        logger.info(f"Analyzing PDF file: {file_path}")
            
        # Call PDF MCP service
        result = call_pdf_mcp_service("analyze_pdf", {"file_path": file_path})
        
        if result["success"]:
            logger.info(f"Successfully analyzed PDF file: {file_path}")
            return jsonify(result["data"])
        else:
            logger.error(f"Failed to analyze PDF file: {file_path}, error: {result['error']}")
            return jsonify({"error": result["error"]}), 500
            
    except Exception as e:
        logger.exception("Unexpected error during PDF analysis")
        return jsonify({"error": f"Unexpected error: {str(e)}"}), 500


@datacenter_bp.route('/pdf/detect_tables', methods=['POST'])
def detect_pdf_tables():
    """
    Detect tables in PDF
    """
    try:
        logger.info("PDF table detection request received")
        
        # Get request parameters
        data = request.get_json()
        if not data:
            logger.warning("No JSON data provided in PDF table detection request")
            return jsonify({"error": "No JSON data provided"}), 400
            
        file_path = data.get('file_path')
        page_number = data.get('page_number')
        
        if not file_path:
            logger.warning("Missing file_path parameter in PDF table detection request")
            return jsonify({"error": "Missing file_path parameter"}), 400
            
        # Construct parameters
        params = {"file_path": file_path}
        if page_number is not None:
            params["page_number"] = page_number
            
        logger.info(f"Detecting tables in PDF file: {file_path}, page: {page_number}")
            
        # Call PDF MCP service
        result = call_pdf_mcp_service("detect_pdf_tables", params)
        
        if result["success"]:
            logger.info(f"Successfully detected tables in PDF file: {file_path}")
            return jsonify(result["data"])
        else:
            logger.error(f"Failed to detect tables in PDF file: {file_path}, error: {result['error']}")
            return jsonify({"error": result["error"]}), 500
            
    except Exception as e:
        logger.exception("Unexpected error during PDF table detection")
        return jsonify({"error": f"Unexpected error: {str(e)}"}), 500


@datacenter_bp.route('/pdf/extract_table', methods=['POST'])
def extract_pdf_table():
    """
    Extract specified table data from PDF
    """
    try:
        logger.info("PDF table extraction request received")
        
        # Get request parameters
        data = request.get_json()
        if not data:
            logger.warning("No JSON data provided in PDF table extraction request")
            return jsonify({"error": "No JSON data provided"}), 400
            
        file_path = data.get('file_path')
        page_number = data.get('page_number')
        table_index = data.get('table_index')
        
        if not all([file_path, page_number, table_index]):
            logger.warning("Missing required parameters in PDF table extraction request")
            return jsonify({"error": "Missing required parameters: file_path, page_number, table_index"}), 400
            
        # Call PDF MCP service
        params = {
            "file_path": file_path,
            "page_number": page_number,
            "table_index": table_index
        }
        
        logger.info(f"Extracting table from PDF file: {file_path}, page: {page_number}, index: {table_index}")
        
        result = call_pdf_mcp_service("extract_pdf_table", params)
        
        if result["success"]:
            logger.info(f"Successfully extracted table from PDF file: {file_path}")
            return jsonify(result["data"])
        else:
            logger.error(f"Failed to extract table from PDF file: {file_path}, error: {result['error']}")
            return jsonify({"error": result["error"]}), 500
            
    except Exception as e:
        logger.exception("Unexpected error during PDF table extraction")
        return jsonify({"error": f"Unexpected error: {str(e)}"}), 500


@datacenter_bp.route('/pdf/export_table_to_csv', methods=['POST'])
def export_pdf_table_to_csv():
    """
    Export specified table from PDF to CSV file
    """
    try:
        logger.info("PDF table CSV export request received")
        
        # Get request parameters
        data = request.get_json()
        if not data:
            logger.warning("No JSON data provided in PDF table CSV export request")
            return jsonify({"error": "No JSON data provided"}), 400
            
        file_path = data.get('file_path')
        page_number = data.get('page_number')
        table_index = data.get('table_index')
        output_dir = data.get('output_dir', '.')
        
        if not all([file_path, page_number, table_index]):
            logger.warning("Missing required parameters in PDF table CSV export request")
            return jsonify({"error": "Missing required parameters: file_path, page_number, table_index"}), 400
            
        # Call PDF MCP service
        params = {
            "file_path": file_path,
            "page_number": page_number,
            "table_index": table_index,
            "output_dir": output_dir
        }
        
        logger.info(f"Exporting table from PDF file: {file_path} to CSV, page: {page_number}, index: {table_index}")
        
        result = call_pdf_mcp_service("export_pdf_table_to_csv", params)
        
        if result["success"]:
            logger.info(f"Successfully exported table from PDF file: {file_path} to CSV")
            return jsonify(result["data"])
        else:
            logger.error(f"Failed to export table from PDF file: {file_path} to CSV, error: {result['error']}")
            return jsonify({"error": result["error"]}), 500
            
    except Exception as e:
        logger.exception("Unexpected error during PDF table CSV export")
        return jsonify({"error": f"Unexpected error: {str(e)}"}), 500


@datacenter_bp.route('/pdf/export_table_to_db', methods=['POST'])
def export_pdf_table_to_db():
    """
    Export specified table from PDF to MySQL database
    """
    try:
        logger.info("PDF table database export request received")
        
        # Get request parameters
        data = request.get_json()
        if not data:
            logger.warning("No JSON data provided in PDF table database export request")
            return jsonify({"error": "No JSON data provided"}), 400
            
        file_path = data.get('file_path')
        page_number = data.get('page_number')
        table_index = data.get('table_index')
        table_name = data.get('table_name')
        
        if not all([file_path, page_number, table_index, table_name]):
            logger.warning("Missing required parameters in PDF table database export request")
            return jsonify({"error": "Missing required parameters: file_path, page_number, table_index, table_name"}), 400
            
        # Call PDF MCP service
        params = {
            "file_path": file_path,
            "page_number": page_number,
            "table_index": table_index,
            "table_name": table_name
        }
        
        logger.info(f"Exporting table from PDF file: {file_path} to database table: {table_name}, page: {page_number}, index: {table_index}")
        
        result = call_pdf_mcp_service("export_pdf_table_to_db", params)
        
        if result["success"]:
            logger.info(f"Successfully exported table from PDF file: {file_path} to database table: {table_name}")
            return jsonify(result["data"])
        else:
            logger.error(f"Failed to export table from PDF file: {file_path} to database table: {table_name}, error: {result['error']}")
            return jsonify({"error": result["error"]}), 500
            
    except Exception as e:
        logger.exception("Unexpected error during PDF table database export")
        return jsonify({"error": f"Unexpected error: {str(e)}"}), 500


# -----------------------------------------------------------------------------
# Dataset reading helpers


def _dataframe_records(df, limit=None):
    """Convert a DataFrame to JSON-serializable records."""
    if limit is not None:
        df = df.head(limit)
    return df.astype(object).where(pd.notnull(df), None).to_dict('records')


def _read_dataset_payload(info, limit=None):
    """
    Read dataset contents into a JSON-serializable payload based on the
    dataset metadata (data_type, format and path).
    """
    data_type = info.get('data_type', 'file')

    if data_type == 'database':
        df = data_table_manager.table_to_dataframe(info['path_or_table'])
        return _dataframe_records(df, limit)

    path = resolve_data_path(info['path_or_table'])
    if not os.path.exists(path):
        raise FileNotFoundError(f"Data file not found: {path}")

    metadata = info.get('metadata') or {}
    fmt = metadata.get('format') or os.path.splitext(path)[1].lstrip('.').lower()

    if fmt == 'csv':
        return _dataframe_records(pd.read_csv(path), limit)
    if fmt == 'xlsx':
        return _dataframe_records(pd.read_excel(path), limit)
    if fmt in ('gpkg', 'shp'):
        import geopandas as gpd
        gdf = gpd.read_file(path)
        gdf = gdf.drop(columns=[c for c in gdf.columns
                                if str(gdf[c].dtype) == 'geometry'])
        return _dataframe_records(gdf, limit)
    if fmt == 'json':
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    if fmt == 'tif':
        import rasterio
        with rasterio.open(path) as src:
            return {
                'width': src.width,
                'height': src.height,
                'crs': str(src.crs),
                'transform': list(src.transform),
                'dtype': src.dtypes[0],
                'nodata': src.nodata,
                'count': src.count,
            }
    if fmt == 'nc':
        data = data_file_manager.read_data(path, 'nc')
        if hasattr(data, 'to_dict'):
            return data.to_dict()
        return str(data)

    # Unknown format: fall back to the generic file reader
    data = data_file_manager.read_data(path)
    if hasattr(data, 'to_dict'):
        return _dataframe_records(data, limit)
    return str(data)


def _dataset_response(dataset_name, city=None, year=None, limit=None):
    """Load a dataset by name and return a standard JSON response."""
    info = dataset_store().get(dataset_name)
    if not info:
        logger.warning(f"Dataset {dataset_name} not found")
        return jsonify({"error": f"Dataset {dataset_name} not found"}), 404

    try:
        data = _read_dataset_payload(info, limit=limit)
    except Exception as e:
        logger.exception(f"Error reading dataset {dataset_name}")
        return jsonify({"error": str(e)}), 500

    payload = {"status": "success", "dataset": dataset_name, "data": data}
    if city is not None:
        payload["city"] = city
    if year is not None:
        payload["year"] = year
    return jsonify(payload)


# -----------------------------------------------------------------------------
# Vehicle / traffic data endpoints (kept for backward compatibility)


@datacenter_bp.route('/vehicles/population', methods=['GET'])
def get_vehicle_population():
    """Get vehicle population data"""
    city = request.args.get('city', 'beijing')
    year = request.args.get('year', 2020, type=int)
    logger.info(f"Vehicle population data request for city: {city}, year: {year}")
    return _dataset_response(f"vehicles_population_{city}_{year}", city, year)


@datacenter_bp.route('/vehicles/age_distribution', methods=['GET'])
def get_vehicle_age_distribution():
    """Get vehicle age distribution data"""
    city = request.args.get('city', 'beijing')
    year = request.args.get('year', 2020, type=int)
    logger.info(f"Vehicle age distribution data request for city: {city}, year: {year}")
    return _dataset_response(f"vehicles_age_distribution_{city}_{year}", city, year)


@datacenter_bp.route('/vehicles/vmt', methods=['GET'])
def get_vehicle_vmt():
    """Get vehicle mileage data"""
    city = request.args.get('city', 'beijing')
    year = request.args.get('year', 2020, type=int)
    logger.info(f"Vehicle VMT data request for city: {city}, year: {year}")
    return _dataset_response(f"vehicles_vmt_{city}_{year}", city, year)


@datacenter_bp.route('/vehicles/fuel_types', methods=['GET'])
def get_vehicle_fuel_types():
    """Get vehicle fuel type data"""
    city = request.args.get('city', 'beijing')
    year = request.args.get('year', 2020, type=int)
    logger.info(f"Vehicle fuel types data request for city: {city}, year: {year}")
    return _dataset_response(f"vehicles_fuel_types_{city}_{year}", city, year)


@datacenter_bp.route('/traffic/speed', methods=['GET'])
def get_traffic_speed():
    """Get traffic speed data"""
    city = request.args.get('city', 'beijing')
    year = request.args.get('year', 2020, type=int)
    logger.info(f"Traffic speed data request for city: {city}, year: {year}")
    return _dataset_response(f"traffic_speed_{city}_{year}", city, year)


@datacenter_bp.route('/traffic/flow', methods=['GET'])
def get_traffic_flow():
    """Get traffic flow data"""
    city = request.args.get('city', 'beijing')
    year = request.args.get('year', 2020, type=int)
    logger.info(f"Traffic flow data request for city: {city}, year: {year}")
    return _dataset_response(f"traffic_flow_{city}_{year}", city, year)


@datacenter_bp.route('/met', methods=['GET'])
def get_met():
    """Get meteorological data for a city and year"""
    city = request.args.get('city', 'beijing')
    year = request.args.get('year', 2020, type=int)
    dataset_name = f"met_{city}_{year}"
    logger.info(f"Meteorological data request for city: {city}, year: {year}")

    info = dataset_store().get(dataset_name)
    if not info:
        return jsonify({"error": f"Dataset {dataset_name} not found"}), 404

    try:
        records = _read_dataset_payload(info)
    except Exception as e:
        logger.exception(f"Error reading meteorological data for {city} {year}")
        return jsonify({"error": str(e)}), 500

    columns = ('temperature', 'humidity', 'pressure', 'wind_speed')
    met = {col: [r.get(col) for r in records if r.get(col) is not None]
           for col in columns}
    return jsonify({
        "status": "success",
        "city": city,
        "year": year,
        "months": [r.get('month') for r in records],
        "met": met,
    })


# -----------------------------------------------------------------------------
# Generic dataset management endpoints (DaaS)


@datacenter_bp.route('/datasets', methods=['GET'])
def list_datasets():
    """List registered datasets, filtered and paginated.

    ``total`` is the number of matches before pagination, so a client can walk the
    catalog without guessing when it has seen everything.
    """
    sector = request.args.get('sector')
    fmt = request.args.get('format')
    query = request.args.get('q')
    limit = request.args.get('limit', type=int)
    offset = request.args.get('offset', type=int) or 0
    store = dataset_store()
    items = store.list(sector=sector, q=query, fmt=fmt, limit=limit, offset=offset)
    return jsonify({
        "status": "success",
        "count": len(items),
        "total": store.count(sector=sector, q=query, fmt=fmt),
        "sector_filter": sector,
        "format_filter": fmt,
        "q": query,
        "limit": limit,
        "offset": offset,
        "datasets": items,
    })


@datacenter_bp.route('/datasets/stats', methods=['GET'])
def dataset_stats():
    """Catalog shape: how many datasets per sector and per format."""
    store = dataset_store()
    formats = {}
    for item in store.list():
        fmt = (item.get("metadata") or {}).get("format", "unknown")
        formats[fmt] = formats.get(fmt, 0) + 1
    return jsonify({
        "status": "success",
        "total": store.count(),
        "sectors": store.sectors(),
        "formats": formats,
    })


@datacenter_bp.route('/datasets/seed', methods=['POST'])
def seed_datasets():
    """Register the shipped file catalog entries that are missing from storage.

    Seeding never overwrites: a name that already exists in the store keeps its
    stored metadata, so a deployment can edit registrations safely.
    """
    added = dataset_store().seed_from_catalog(dataset_catalog.list_datasets())
    return jsonify({"status": "success", "seeded": added,
                    "total": dataset_store().count()})


@datacenter_bp.route('/datasets/<name>', methods=['GET'])
def get_dataset(name):
    """Get metadata of a single dataset"""
    info = dataset_store().get(name)
    if not info:
        return jsonify({"error": f"Dataset {name} not found"}), 404
    return jsonify({"status": "success", "dataset": info})


@datacenter_bp.route('/datasets/<name>/records', methods=['GET'])
def get_dataset_records(name):
    """Read records of a dataset (csv/gpkg/json/tif...)"""
    limit = request.args.get('limit', type=int)
    return _dataset_response(name, limit=limit)


@datacenter_bp.route('/datasets/<name>/preview', methods=['GET'])
def preview_dataset(name):
    """First rows plus the column list, for a catalog browser."""
    rows = request.args.get('rows', 10, type=int)
    info = dataset_store().get(name)
    if not info:
        return jsonify({"error": f"Dataset {name} not found"}), 404
    try:
        data = _read_dataset_payload(info, limit=rows)
    except Exception as e:
        logger.exception(f"Error previewing dataset {name}")
        return jsonify({"error": str(e)}), 500

    columns = []
    if isinstance(data, list):
        for row in data:
            for key in row:
                if key not in columns:
                    columns.append(key)
    elif isinstance(data, dict):
        columns = list(data.keys())
    return jsonify({
        "status": "success",
        "dataset": name,
        "kind": "records" if isinstance(data, list) else "structured",
        "columns": columns,
        "rows": data if isinstance(data, list) else None,
        "preview": data if not isinstance(data, list) else None,
    })


@datacenter_bp.route('/datasets', methods=['POST'])
def register_dataset():
    """Register a new dataset in the catalog"""
    data = request.get_json(silent=True)
    if not data or not data.get('name'):
        return jsonify({"error": "Missing required field: name"}), 400

    name = data['name']
    if name in _RESERVED_DATASET_NAMES:
        return jsonify({"error": f"Dataset name {name} is reserved by the catalog API"}), 400

    stored = dataset_store().add(
        name, data.get('description', ''), data.get('data_type', 'file'),
        data.get('path_or_table', ''), data.get('metadata') or {})
    if not stored:
        return jsonify({"error": f"Dataset {name} already exists"}), 409

    logger.info(f"Dataset registered: {name} -> {data.get('path_or_table', '')}")
    return jsonify({"status": "success", "name": name,
                    "dataset": dataset_store().get(name),
                    "message": "Dataset registered successfully"})


@datacenter_bp.route('/datasets/<name>', methods=['PUT'])
def update_dataset(name):
    """Update the metadata of one dataset.

    Omitted fields keep their stored value and ``metadata`` is merged unless the
    caller asks for a replacement, so a partial edit cannot wipe catalog details.
    """
    data = request.get_json(silent=True)
    if data is None:
        return jsonify({"error": "No JSON data provided"}), 400

    store = dataset_store()
    if not store.get(name):
        return jsonify({"error": f"Dataset {name} not found"}), 404

    updated = store.update(
        name,
        description=data.get('description'),
        data_type=data.get('data_type'),
        path_or_table=data.get('path_or_table'),
        metadata=data.get('metadata'),
        merge_metadata=bool(data.get('merge_metadata', True)),
    )
    if not updated:
        return jsonify({"error": "Nothing to update"}), 400
    return jsonify({"status": "success", "name": name,
                    "dataset": store.get(name),
                    "message": "Dataset updated successfully"})


@datacenter_bp.route('/datasets/<name>', methods=['DELETE'])
def delete_dataset(name):
    """Remove a dataset registration from the catalog.

    Only metadata is deleted, never the data file: removing a file from a shared
    data directory is an operator decision, not a side effect of an API call.
    """
    removed = dataset_store().delete(name)
    if not removed:
        return jsonify({"error": f"Dataset {name} not found"}), 404
    logger.info(f"Dataset removed: {name}")
    return jsonify({"status": "success", "name": name,
                    "message": "Dataset deleted successfully"})
