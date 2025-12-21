#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""
Data file module for CEMIS.
Handles reading data from files or writing data to files based on data type.
Supports CSV, Excel, and NetCDF formats.
"""

import pandas as pd
import xarray as xr
import os
from typing import Union, Dict, Any, Optional
from config import DATA_STORE_ROOT_DIR, SUPPORTED_FORMATS


class DataFileManager:
    """
    Manages reading from and writing to various data file formats.
    """

    def __init__(self, root_dir: str = None):
        """
        Initialize DataFileManager.
        
        Args:
            root_dir (str, optional): Root directory for data files. 
                                     Uses config value if not provided.
        """
        self.root_dir = root_dir or DATA_STORE_ROOT_DIR
        self.supported_formats = SUPPORTED_FORMATS

    def _get_full_path(self, file_path: str) -> str:
        """
        Get full path for a file.
        
        Args:
            file_path (str): Relative or absolute file path
            
        Returns:
            str: Full file path
        """
        if os.path.isabs(file_path):
            return file_path
        return os.path.join(self.root_dir, file_path)

    def read_csv(self, file_path: str, **kwargs) -> pd.DataFrame:
        """
        Read data from a CSV file.
        
        Args:
            file_path (str): Path to the CSV file
            **kwargs: Additional arguments to pass to pandas.read_csv
            
        Returns:
            pd.DataFrame: Data read from the CSV file
        """
        full_path = self._get_full_path(file_path)
        try:
            return pd.read_csv(full_path, **kwargs)
        except Exception as e:
            print(f"Error reading CSV file {full_path}: {e}")
            raise

    def write_csv(self, data: pd.DataFrame, file_path: str, **kwargs) -> bool:
        """
        Write data to a CSV file.
        
        Args:
            data (pd.DataFrame): Data to write
            file_path (str): Path to the CSV file
            **kwargs: Additional arguments to pass to DataFrame.to_csv
            
        Returns:
            bool: True if successful, False otherwise
        """
        full_path = self._get_full_path(file_path)
        try:
            # Ensure directory exists
            os.makedirs(os.path.dirname(full_path), exist_ok=True)
            data.to_csv(full_path, **kwargs)
            return True
        except Exception as e:
            print(f"Error writing CSV file {full_path}: {e}")
            return False

    def read_excel(self, file_path: str, **kwargs) -> Union[pd.DataFrame, Dict[str, pd.DataFrame]]:
        """
        Read data from an Excel file.
        
        Args:
            file_path (str): Path to the Excel file
            **kwargs: Additional arguments to pass to pandas.read_excel
            
        Returns:
            pd.DataFrame or dict: Data read from the Excel file.
                                 If multiple sheets, returns a dictionary.
        """
        full_path = self._get_full_path(file_path)
        try:
            return pd.read_excel(full_path, **kwargs)
        except Exception as e:
            print(f"Error reading Excel file {full_path}: {e}")
            raise

    def write_excel(self, data: Union[pd.DataFrame, Dict[str, pd.DataFrame]], 
                   file_path: str, **kwargs) -> bool:
        """
        Write data to an Excel file.
        
        Args:
            data (pd.DataFrame or dict): Data to write.
                                       If dict, keys are sheet names.
            file_path (str): Path to the Excel file
            **kwargs: Additional arguments to pass to DataFrame.to_excel or 
                     pd.ExcelWriter
                    
        Returns:
            bool: True if successful, False otherwise
        """
        full_path = self._get_full_path(file_path)
        try:
            # Ensure directory exists
            os.makedirs(os.path.dirname(full_path), exist_ok=True)
            
            if isinstance(data, dict):
                with pd.ExcelWriter(full_path, **kwargs) as writer:
                    for sheet_name, df in data.items():
                        df.to_excel(writer, sheet_name=sheet_name, index=False)
            else:
                data.to_excel(full_path, index=False, **kwargs)
            return True
        except Exception as e:
            print(f"Error writing Excel file {full_path}: {e}")
            return False

    def read_netcdf(self, file_path: str, **kwargs) -> xr.Dataset:
        """
        Read data from a NetCDF file.
        
        Args:
            file_path (str): Path to the NetCDF file
            **kwargs: Additional arguments to pass to xarray.open_dataset
            
        Returns:
            xr.Dataset: Data read from the NetCDF file
        """
        full_path = self._get_full_path(file_path)
        try:
            return xr.open_dataset(full_path, **kwargs)
        except Exception as e:
            print(f"Error reading NetCDF file {full_path}: {e}")
            raise

    def write_netcdf(self, data: xr.Dataset, file_path: str, **kwargs) -> bool:
        """
        Write data to a NetCDF file.
        
        Args:
            data (xr.Dataset): Data to write
            file_path (str): Path to the NetCDF file
            **kwargs: Additional arguments to pass to Dataset.to_netcdf
            
        Returns:
            bool: True if successful, False otherwise
        """
        full_path = self._get_full_path(file_path)
        try:
            # Ensure directory exists
            os.makedirs(os.path.dirname(full_path), exist_ok=True)
            data.to_netcdf(full_path, **kwargs)
            return True
        except Exception as e:
            print(f"Error writing NetCDF file {full_path}: {e}")
            return False

    def read_data(self, file_path: str, file_type: str = None, **kwargs) -> Any:
        """
        Read data from a file based on its extension or specified type.
        
        Args:
            file_path (str): Path to the file
            file_type (str, optional): File type ('csv', 'xlsx', 'nc').
                                     If not provided, determined from file extension.
            **kwargs: Additional arguments to pass to the specific reader
            
        Returns:
            Data read from the file in appropriate format
        """
        if not file_type:
            _, ext = os.path.splitext(file_path)
            file_type = ext.lower()[1:]  # Remove the leading dot
            
        if file_type not in self.supported_formats:
            raise ValueError(f"Unsupported file type: {file_type}")
            
        if file_type == 'csv':
            return self.read_csv(file_path, **kwargs)
        elif file_type == 'xlsx':
            return self.read_excel(file_path, **kwargs)
        elif file_type == 'nc':
            return self.read_netcdf(file_path, **kwargs)
        else:
            raise ValueError(f"Unsupported file type: {file_type}")

    def write_data(self, data: Any, file_path: str, file_type: str = None, **kwargs) -> bool:
        """
        Write data to a file based on its extension or specified type.
        
        Args:
            data: Data to write
            file_path (str): Path to the file
            file_type (str, optional): File type ('csv', 'xlsx', 'nc').
                                     If not provided, determined from file extension.
            **kwargs: Additional arguments to pass to the specific writer
            
        Returns:
            bool: True if successful, False otherwise
        """
        if not file_type:
            _, ext = os.path.splitext(file_path)
            file_type = ext.lower()[1:]  # Remove the leading dot
            
        if file_type not in self.supported_formats:
            raise ValueError(f"Unsupported file type: {file_type}")
            
        if file_type == 'csv':
            if isinstance(data, pd.DataFrame):
                return self.write_csv(data, file_path, **kwargs)
            else:
                raise TypeError("Data must be a pandas DataFrame for CSV files")
        elif file_type == 'xlsx':
            if isinstance(data, (pd.DataFrame, dict)):
                return self.write_excel(data, file_path, **kwargs)
            else:
                raise TypeError("Data must be a pandas DataFrame or dict for Excel files")
        elif file_type == 'nc':
            if isinstance(data, xr.Dataset):
                return self.write_netcdf(data, file_path, **kwargs)
            else:
                raise TypeError("Data must be an xarray Dataset for NetCDF files")
        else:
            raise ValueError(f"Unsupported file type: {file_type}")


# Global instance for easy access
data_file_manager = DataFileManager()