#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import logging
from flask import Blueprint, jsonify, request
from services.data.dataset import dataset_manager
from services.data.datafile import data_file_manager
from services.data.datatable import data_table_manager
import os
import requests
import json

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create blueprint
datacenter_bp = Blueprint('datacenter', __name__)

# PDF MCP service address configuration
PDF_MCP_SERVICE_URL = os.environ.get('PDF_MCP_SERVICE_URL', 'http://localhost:8081')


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


@datacenter_bp.route('/vehicles/population', methods=['GET'])
def get_vehicle_population():
    """Get vehicle population data"""
    city = request.args.get('city', 'beijing')
    year = request.args.get('year', 2020, type=int)
    
    try:
        logger.info(f"Vehicle population data request for city: {city}, year: {year}")
        
        # Get information from dataset
        dataset_name = f"vehicles_population_{city}_{year}"
        dataset_info = dataset_manager.get_dataset(dataset_name)
        
        if not dataset_info:
            logger.warning(f"Dataset {dataset_name} not found")
            return jsonify({"error": f"Dataset {dataset_name} not found"}), 404
            
        # Read data according to data type
        if dataset_info['data_type'] == 'file':
            file_path = dataset_info['path_or_table']
            data = data_file_manager.read_data(file_path)
            if hasattr(data, 'to_dict'):
                data = data.to_dict()
        elif dataset_info['data_type'] == 'database':
            table_name = dataset_info['path_or_table']
            data = data_table_manager.table_to_dataframe(table_name)
            if hasattr(data, 'to_dict'):
                data = data.to_dict()
        else:
            # Try to extract from metadata if available
            metadata = dataset_info.get('metadata', {})
            data = metadata.get('data', {})
            
        logger.info(f"Successfully retrieved vehicle population data for city: {city}, year: {year}")
        return jsonify(data)
    except Exception as e:
        logger.exception(f"Error retrieving vehicle population data for city: {city}, year: {year}")
        return jsonify({"error": str(e)}), 500


@datacenter_bp.route('/vehicles/age_distribution', methods=['GET'])
def get_vehicle_age_distribution():
    """Get vehicle age distribution data"""
    city = request.args.get('city', 'beijing')
    year = request.args.get('year', 2020, type=int)
    
    try:
        logger.info(f"Vehicle age distribution data request for city: {city}, year: {year}")
        
        # Get information from dataset
        dataset_name = f"vehicles_age_distribution_{city}_{year}"
        dataset_info = dataset_manager.get_dataset(dataset_name)
        
        if not dataset_info:
            logger.warning(f"Dataset {dataset_name} not found")
            return jsonify({"error": f"Dataset {dataset_name} not found"}), 404
            
        # Read data according to data type
        if dataset_info['data_type'] == 'file':
            file_path = dataset_info['path_or_table']
            data = data_file_manager.read_data(file_path)
            if hasattr(data, 'to_dict'):
                data = data.to_dict()
        elif dataset_info['data_type'] == 'database':
            table_name = dataset_info['path_or_table']
            data = data_table_manager.table_to_dataframe(table_name)
            if hasattr(data, 'to_dict'):
                data = data.to_dict()
        else:
            # Try to extract from metadata if available
            metadata = dataset_info.get('metadata', {})
            data = metadata.get('data', {})
            
        logger.info(f"Successfully retrieved vehicle age distribution data for city: {city}, year: {year}")
        return jsonify(data)
    except Exception as e:
        logger.exception(f"Error retrieving vehicle age distribution data for city: {city}, year: {year}")
        return jsonify({"error": str(e)}), 500


@datacenter_bp.route('/vehicles/vmt', methods=['GET'])
def get_vehicle_vmt():
    """Get vehicle mileage data"""
    city = request.args.get('city', 'beijing')
    year = request.args.get('year', 2020, type=int)
    
    try:
        logger.info(f"Vehicle VMT data request for city: {city}, year: {year}")
        
        # Get information from dataset
        dataset_name = f"vehicles_vmt_{city}_{year}"
        dataset_info = dataset_manager.get_dataset(dataset_name)
        
        if not dataset_info:
            logger.warning(f"Dataset {dataset_name} not found")
            return jsonify({"error": f"Dataset {dataset_name} not found"}), 404
            
        # Read data according to data type
        if dataset_info['data_type'] == 'file':
            file_path = dataset_info['path_or_table']
            data = data_file_manager.read_data(file_path)
            if hasattr(data, 'to_dict'):
                data = data.to_dict()
        elif dataset_info['data_type'] == 'database':
            table_name = dataset_info['path_or_table']
            data = data_table_manager.table_to_dataframe(table_name)
            if hasattr(data, 'to_dict'):
                data = data.to_dict()
        else:
            # Try to extract from metadata if available
            metadata = dataset_info.get('metadata', {})
            data = metadata.get('data', {})
            
        logger.info(f"Successfully retrieved vehicle VMT data for city: {city}, year: {year}")
        return jsonify(data)
    except Exception as e:
        logger.exception(f"Error retrieving vehicle VMT data for city: {city}, year: {year}")
        return jsonify({"error": str(e)}), 500


@datacenter_bp.route('/vehicles/fuel_types', methods=['GET'])
def get_vehicle_fuel_types():
    """Get vehicle fuel type data"""
    city = request.args.get('city', 'beijing')
    year = request.args.get('year', 2020, type=int)
    
    try:
        logger.info(f"Vehicle fuel types data request for city: {city}, year: {year}")
        
        # Get information from dataset
        dataset_name = f"vehicles_fuel_types_{city}_{year}"
        dataset_info = dataset_manager.get_dataset(dataset_name)
        
        if not dataset_info:
            logger.warning(f"Dataset {dataset_name} not found")
            return jsonify({"error": f"Dataset {dataset_name} not found"}), 404
            
        # Read data according to data type
        if dataset_info['data_type'] == 'file':
            file_path = dataset_info['path_or_table']
            data = data_file_manager.read_data(file_path)
            if hasattr(data, 'to_dict'):
                data = data.to_dict()
        elif dataset_info['data_type'] == 'database':
            table_name = dataset_info['path_or_table']
            data = data_table_manager.table_to_dataframe(table_name)
            if hasattr(data, 'to_dict'):
                data = data.to_dict()
        else:
            # Try to extract from metadata if available
            metadata = dataset_info.get('metadata', {})
            data = metadata.get('data', {})
            
        logger.info(f"Successfully retrieved vehicle fuel types data for city: {city}, year: {year}")
        return jsonify(data)
    except Exception as e:
        logger.exception(f"Error retrieving vehicle fuel types data for city: {city}, year: {year}")
        return jsonify({"error": str(e)}), 500


@datacenter_bp.route('/traffic/speed', methods=['GET'])
def get_traffic_speed():
    """Get traffic speed data"""
    city = request.args.get('city', 'beijing')
    year = request.args.get('year', 2020, type=int)
    
    try:
        logger.info(f"Traffic speed data request for city: {city}, year: {year}")
        
        # Get information from dataset
        dataset_name = f"traffic_speed_{city}_{year}"
        dataset_info = dataset_manager.get_dataset(dataset_name)
        
        if not dataset_info:
            logger.warning(f"Dataset {dataset_name} not found")
            return jsonify({"error": f"Dataset {dataset_name} not found"}), 404
            
        # Read data according to data type
        if dataset_info['data_type'] == 'file':
            file_path = dataset_info['path_or_table']
            data = data_file_manager.read_data(file_path)
            if hasattr(data, 'to_dict'):
                data = data.to_dict()
        elif dataset_info['data_type'] == 'database':
            table_name = dataset_info['path_or_table']
            data = data_table_manager.table_to_dataframe(table_name)
            if hasattr(data, 'to_dict'):
                data = data.to_dict()
        else:
            # Try to extract from metadata if available
            metadata = dataset_info.get('metadata', {})
            data = metadata.get('data', {})
            
        logger.info(f"Successfully retrieved traffic speed data for city: {city}, year: {year}")
        return jsonify(data)
    except Exception as e:
        logger.exception(f"Error retrieving traffic speed data for city: {city}, year: {year}")
        return jsonify({"error": str(e)}), 500


@datacenter_bp.route('/traffic/flow', methods=['GET'])
def get_traffic_flow():
    """Get traffic flow data"""
    city = request.args.get('city', 'beijing')
    year = request.args.get('year', 2020, type=int)
    
    try:
        logger.info(f"Traffic flow data request for city: {city}, year: {year}")
        
        # Get information from dataset
        dataset_name = f"traffic_flow_{city}_{year}"
        dataset_info = dataset_manager.get_dataset(dataset_name)
        
        if not dataset_info:
            logger.warning(f"Dataset {dataset_name} not found")
            return jsonify({"error": f"Dataset {dataset_name} not found"}), 404
            
        # Read data according to data type
        if dataset_info['data_type'] == 'file':
            file_path = dataset_info['path_or_table']
            data = data_file_manager.read_data(file_path)
            if hasattr(data, 'to_dict'):
                data = data.to_dict()
        elif dataset_info['data_type'] == 'database':
            table_name = dataset_info['path_or_table']
            data = data_table_manager.table_to_dataframe(table_name)
            if hasattr(data, 'to_dict'):
                data = data.to_dict()
        else:
            # Try to extract from metadata if available
            metadata = dataset_info.get('metadata', {})
            data = metadata.get('data', {})
            
        logger.info(f"Successfully retrieved traffic flow data for city: {city}, year: {year}")
        return jsonify(data)
    except Exception as e:
        logger.exception(f"Error retrieving traffic flow data for city: {city}, year: {year}")
        return jsonify({"error": str(e)}), 500