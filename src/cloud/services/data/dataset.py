#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""
Dataset management module for CEMIS.
Handles metadata information, data types, and data paths/library names/table names.
These information is stored in MySQL database.
"""

import mysql.connector
from mysql.connector import Error
import json
from typing import Dict, Any, Optional
from config import DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME


class DatasetManager:
    """
    Manages datasets metadata in MySQL database.
    """

    def __init__(self):
        """Initialize DatasetManager with database connection parameters."""
        self.db_config = {
            'host': DB_HOST,
            'port': DB_PORT,
            'user': DB_USER,
            'password': DB_PASSWORD,
            'database': DB_NAME
        }
        self.connection = None

    def connect(self) -> bool:
        """
        Establish connection to MySQL database.
        
        Returns:
            bool: True if connection successful, False otherwise
        """
        try:
            self.connection = mysql.connector.connect(**self.db_config)
            return self.connection.is_connected()
        except Error as e:
            print(f"Error connecting to MySQL: {e}")
            return False

    def disconnect(self):
        """Close database connection."""
        if self.connection and self.connection.is_connected():
            self.connection.close()

    def create_dataset_table(self):
        """
        Create the datasets table if it doesn't exist.
        """
        create_table_query = """
        CREATE TABLE IF NOT EXISTS datasets (
            id INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(255) NOT NULL UNIQUE,
            description TEXT,
            data_type VARCHAR(50) NOT NULL,
            path_or_table VARCHAR(500),
            metadata JSON,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
        )
        """
        
        try:
            if not self.connection or not self.connection.is_connected():
                self.connect()
                
            cursor = self.connection.cursor()
            cursor.execute(create_table_query)
            self.connection.commit()
            cursor.close()
        except Error as e:
            print(f"Error creating datasets table: {e}")

    def add_dataset(self, name: str, description: str, data_type: str, 
                   path_or_table: str, metadata: Dict[str, Any] = None) -> bool:
        """
        Add a new dataset to the database.
        
        Args:
            name (str): Dataset name
            description (str): Dataset description
            data_type (str): Type of data (e.g., 'file', 'database')
            path_or_table (str): Path to file or database table name
            metadata (dict): Additional metadata
            
        Returns:
            bool: True if successful, False otherwise
        """
        insert_query = """
        INSERT INTO datasets (name, description, data_type, path_or_table, metadata)
        VALUES (%s, %s, %s, %s, %s)
        """
        
        try:
            if not self.connection or not self.connection.is_connected():
                self.connect()
                
            cursor = self.connection.cursor()
            cursor.execute(insert_query, (
                name, 
                description, 
                data_type, 
                path_or_table, 
                json.dumps(metadata) if metadata else None
            ))
            self.connection.commit()
            cursor.close()
            return True
        except Error as e:
            print(f"Error adding dataset: {e}")
            return False

    def get_dataset(self, name: str) -> Optional[Dict[str, Any]]:
        """
        Retrieve dataset information by name.
        
        Args:
            name (str): Dataset name
            
        Returns:
            dict: Dataset information or None if not found
        """
        select_query = "SELECT * FROM datasets WHERE name = %s"
        
        try:
            if not self.connection or not self.connection.is_connected():
                self.connect()
                
            cursor = self.connection.cursor(dictionary=True)
            cursor.execute(select_query, (name,))
            result = cursor.fetchone()
            cursor.close()
            
            if result and result['metadata']:
                result['metadata'] = json.loads(result['metadata'])
                
            return result
        except Error as e:
            print(f"Error retrieving dataset: {e}")
            return None

    def update_dataset(self, name: str, description: str = None, 
                      data_type: str = None, path_or_table: str = None, 
                      metadata: Dict[str, Any] = None) -> bool:
        """
        Update dataset information.
        
        Args:
            name (str): Dataset name
            description (str, optional): Dataset description
            data_type (str, optional): Type of data
            path_or_table (str, optional): Path to file or database table name
            metadata (dict, optional): Additional metadata
            
        Returns:
            bool: True if successful, False otherwise
        """
        update_fields = []
        params = []
        
        if description is not None:
            update_fields.append("description = %s")
            params.append(description)
            
        if data_type is not None:
            update_fields.append("data_type = %s")
            params.append(data_type)
            
        if path_or_table is not None:
            update_fields.append("path_or_table = %s")
            params.append(path_or_table)
            
        if metadata is not None:
            update_fields.append("metadata = %s")
            params.append(json.dumps(metadata))
            
        if not update_fields:
            return True  # Nothing to update
            
        params.append(name)  # For WHERE clause
        update_query = f"UPDATE datasets SET {', '.join(update_fields)} WHERE name = %s"
        
        try:
            if not self.connection or not self.connection.is_connected():
                self.connect()
                
            cursor = self.connection.cursor()
            cursor.execute(update_query, params)
            self.connection.commit()
            affected_rows = cursor.rowcount
            cursor.close()
            return affected_rows > 0
        except Error as e:
            print(f"Error updating dataset: {e}")
            return False

    def delete_dataset(self, name: str) -> bool:
        """
        Delete a dataset by name.
        
        Args:
            name (str): Dataset name
            
        Returns:
            bool: True if successful, False otherwise
        """
        delete_query = "DELETE FROM datasets WHERE name = %s"
        
        try:
            if not self.connection or not self.connection.is_connected():
                self.connect()
                
            cursor = self.connection.cursor()
            cursor.execute(delete_query, (name,))
            self.connection.commit()
            affected_rows = cursor.rowcount
            cursor.close()
            return affected_rows > 0
        except Error as e:
            print(f"Error deleting dataset: {e}")
            return False

    def list_datasets(self) -> list:
        """
        List all datasets.
        
        Returns:
            list: List of dataset names
        """
        select_query = "SELECT name FROM datasets"
        
        try:
            if not self.connection or not self.connection.is_connected():
                self.connect()
                
            cursor = self.connection.cursor()
            cursor.execute(select_query)
            results = cursor.fetchall()
            cursor.close()
            return [row[0] for row in results]
        except Error as e:
            print(f"Error listing datasets: {e}")
            return []


# Global instance for easy access
dataset_manager = DatasetManager()