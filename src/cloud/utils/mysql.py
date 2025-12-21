#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""
MySQL database access utility for CEMIS project.
This module provides a unified interface for accessing MySQL databases.
"""

import mysql.connector
from mysql.connector import Error
import config
from typing import Dict, Any, List, Optional, Union
import pandas as pd


class MySQLUtil:
    """A utility class for MySQL database operations."""

    def __init__(self, host: str = None, port: int = None, user: str = None, 
                 password: str = None, database: str = None):
        """
        Initialize MySQL utility with connection parameters.
        
        Args:
            host (str, optional): Database host. Defaults to config.DB_HOST.
            port (int, optional): Database port. Defaults to config.DB_PORT.
            user (str, optional): Database user. Defaults to config.DB_USER.
            password (str, optional): Database password. Defaults to config.DB_PASSWORD.
            database (str, optional): Database name. Defaults to None.
        """
        self.host = host or getattr(config, 'DB_HOST', 'localhost')
        self.port = port or getattr(config, 'DB_PORT', 3306)
        self.user = user or getattr(config, 'DB_USER', 'root')
        self.password = password or getattr(config, 'DB_PASSWORD', '')
        self.database = database
        self.connection = None

    def connect(self) -> bool:
        """
        Establish connection to MySQL database.
        
        Returns:
            bool: True if connection successful, False otherwise
        """
        try:
            db_config = {
                'host': self.host,
                'port': self.port,
                'user': self.user,
                'password': self.password
            }
            
            if self.database:
                db_config['database'] = self.database
                
            self.connection = mysql.connector.connect(**db_config)
            return self.connection.is_connected()
        except Error as e:
            print(f"Error connecting to MySQL: {e}")
            return False

    def disconnect(self):
        """Close database connection."""
        if self.connection and self.connection.is_connected():
            self.connection.close()

    def execute_query(self, query: str, params: Optional[tuple] = None) -> List[Dict]:
        """
        Execute a SELECT query and return results.
        
        Args:
            query (str): SQL query to execute
            params (tuple, optional): Query parameters
            
        Returns:
            List[Dict]: Query results as list of dictionaries
        """
        try:
            if not self.connection or not self.connection.is_connected():
                if not self.connect():
                    raise RuntimeError("Failed to connect to database")
            
            cursor = self.connection.cursor(dictionary=True)
            cursor.execute(query, params or ())
            results = cursor.fetchall()
            cursor.close()
            return results
            
        except Exception as e:
            raise RuntimeError(f"Failed to execute query: {str(e)}")

    def execute_update(self, query: str, params: Optional[tuple] = None) -> int:
        """
        Execute an INSERT, UPDATE, or DELETE query.
        
        Args:
            query (str): SQL query to execute
            params (tuple, optional): Query parameters
            
        Returns:
            int: Number of affected rows
        """
        try:
            if not self.connection or not self.connection.is_connected():
                if not self.connect():
                    raise RuntimeError("Failed to connect to database")
            
            cursor = self.connection.cursor()
            cursor.execute(query, params or ())
            self.connection.commit()
            affected_rows = cursor.rowcount
            cursor.close()
            return affected_rows
            
        except Exception as e:
            self.connection.rollback()
            raise RuntimeError(f"Failed to execute update: {str(e)}")

    def execute_many(self, query: str, params_list: List[tuple]) -> int:
        """
        Execute a query multiple times with different parameter sets.
        
        Args:
            query (str): SQL query to execute
            params_list (List[tuple]): List of parameter tuples
            
        Returns:
            int: Total number of affected rows
        """
        try:
            if not self.connection or not self.connection.is_connected():
                if not self.connect():
                    raise RuntimeError("Failed to connect to database")
            
            cursor = self.connection.cursor()
            cursor.executemany(query, params_list)
            self.connection.commit()
            affected_rows = cursor.rowcount
            cursor.close()
            return affected_rows
            
        except Exception as e:
            self.connection.rollback()
            raise RuntimeError(f"Failed to execute many queries: {str(e)}")

    def query_to_dataframe(self, query: str, params: Optional[tuple] = None) -> pd.DataFrame:
        """
        Execute a SELECT query and return results as a pandas DataFrame.
        
        Args:
            query (str): SQL query to execute
            params (tuple, optional): Query parameters
            
        Returns:
            pd.DataFrame: Query results as DataFrame
        """
        try:
            if not self.connection or not self.connection.is_connected():
                if not self.connect():
                    raise RuntimeError("Failed to connect to database")
            
            df = pd.read_sql(query, self.connection, params=params)
            return df
            
        except Exception as e:
            raise RuntimeError(f"Failed to execute query and convert to DataFrame: {str(e)}")

    def get_table_structure(self, table_name: str) -> List[Dict]:
        """
        Get the structure of a table.
        
        Args:
            table_name (str): Name of the table
            
        Returns:
            List[Dict]: Table structure information
        """
        query = f"DESCRIBE `{table_name}`"
        return self.execute_query(query)

    def get_table_names(self) -> List[str]:
        """
        Get list of table names in the current database.
        
        Returns:
            List[str]: List of table names
        """
        query = "SHOW TABLES"
        results = self.execute_query(query)
        # Results will have keys like 'Tables_in_database_name'
        # Extract the table names
        table_names = []
        for row in results:
            table_names.extend(row.values())
        return table_names

    def table_exists(self, table_name: str) -> bool:
        """
        Check if a table exists in the current database.
        
        Args:
            table_name (str): Name of the table to check
            
        Returns:
            bool: True if table exists, False otherwise
        """
        try:
            self.execute_query(f"SELECT 1 FROM `{table_name}` LIMIT 1")
            return True
        except Exception:
            return False