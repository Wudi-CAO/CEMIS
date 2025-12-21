#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""
Database table module for CEMIS.
Handles CRUD operations on tables and SQL execution.
"""

import mysql.connector
from mysql.connector import Error
import pandas as pd
from typing import List, Dict, Any, Optional, Union
from config import DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME


class DataTableManager:
    """
    Manages database table operations including CRUD and SQL execution.
    """

    def __init__(self):
        """Initialize DataTableManager with database connection parameters."""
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

    def execute_query(self, query: str, params: Optional[tuple] = None) -> List[Dict[str, Any]]:
        """
        Execute a SELECT query and return results.
        
        Args:
            query (str): SQL query to execute
            params (tuple, optional): Parameters for the query
            
        Returns:
            list: Query results as list of dictionaries
        """
        try:
            if not self.connection or not self.connection.is_connected():
                self.connect()
                
            cursor = self.connection.cursor(dictionary=True)
            cursor.execute(query, params or ())
            results = cursor.fetchall()
            cursor.close()
            return results
        except Error as e:
            print(f"Error executing query: {e}")
            raise

    def execute_update(self, query: str, params: Optional[tuple] = None) -> int:
        """
        Execute an INSERT, UPDATE, or DELETE query.
        
        Args:
            query (str): SQL query to execute
            params (tuple, optional): Parameters for the query
            
        Returns:
            int: Number of affected rows
        """
        try:
            if not self.connection or not self.connection.is_connected():
                self.connect()
                
            cursor = self.connection.cursor()
            cursor.execute(query, params or ())
            self.connection.commit()
            affected_rows = cursor.rowcount
            cursor.close()
            return affected_rows
        except Error as e:
            print(f"Error executing update: {e}")
            self.connection.rollback()
            raise

    def execute_many(self, query: str, params_list: List[tuple]) -> int:
        """
        Execute a query with multiple parameter sets.
        
        Args:
            query (str): SQL query to execute
            params_list (list): List of parameter tuples
            
        Returns:
            int: Number of affected rows
        """
        try:
            if not self.connection or not self.connection.is_connected():
                self.connect()
                
            cursor = self.connection.cursor()
            cursor.executemany(query, params_list)
            self.connection.commit()
            affected_rows = cursor.rowcount
            cursor.close()
            return affected_rows
        except Error as e:
            print(f"Error executing many: {e}")
            self.connection.rollback()
            raise

    def create_table(self, table_name: str, columns: Dict[str, str]) -> bool:
        """
        Create a new table.
        
        Args:
            table_name (str): Name of the table to create
            columns (dict): Dictionary mapping column names to their definitions
            
        Returns:
            bool: True if successful, False otherwise
        """
        columns_def = ", ".join([f"{name} {definition}" for name, definition in columns.items()])
        create_query = f"CREATE TABLE IF NOT EXISTS {table_name} ({columns_def})"
        
        try:
            self.execute_update(create_query)
            return True
        except Error as e:
            print(f"Error creating table {table_name}: {e}")
            return False

    def drop_table(self, table_name: str) -> bool:
        """
        Drop a table.
        
        Args:
            table_name (str): Name of the table to drop
            
        Returns:
            bool: True if successful, False otherwise
        """
        drop_query = f"DROP TABLE IF EXISTS {table_name}"
        
        try:
            self.execute_update(drop_query)
            return True
        except Error as e:
            print(f"Error dropping table {table_name}: {e}")
            return False

    def insert_row(self, table_name: str, data: Dict[str, Any]) -> bool:
        """
        Insert a single row into a table.
        
        Args:
            table_name (str): Name of the table
            data (dict): Dictionary mapping column names to values
            
        Returns:
            bool: True if successful, False otherwise
        """
        columns = ", ".join(data.keys())
        placeholders = ", ".join(["%s"] * len(data))
        insert_query = f"INSERT INTO {table_name} ({columns}) VALUES ({placeholders})"
        
        try:
            self.execute_update(insert_query, tuple(data.values()))
            return True
        except Error as e:
            print(f"Error inserting row into {table_name}: {e}")
            return False

    def insert_rows(self, table_name: str, data: List[Dict[str, Any]]) -> int:
        """
        Insert multiple rows into a table.
        
        Args:
            table_name (str): Name of the table
            data (list): List of dictionaries mapping column names to values
            
        Returns:
            int: Number of inserted rows
        """
        if not data:
            return 0
            
        columns = ", ".join(data[0].keys())
        placeholders = ", ".join(["%s"] * len(data[0]))
        insert_query = f"INSERT INTO {table_name} ({columns}) VALUES ({placeholders})"
        
        params_list = [tuple(row.values()) for row in data]
        
        try:
            return self.execute_many(insert_query, params_list)
        except Error as e:
            print(f"Error inserting rows into {table_name}: {e}")
            return 0

    def select_rows(self, table_name: str, conditions: Optional[Dict[str, Any]] = None,
                   columns: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        """
        Select rows from a table.
        
        Args:
            table_name (str): Name of the table
            conditions (dict, optional): Dictionary mapping column names to values for WHERE clause
            columns (list, optional): List of column names to select. If None, selects all.
            
        Returns:
            list: Selected rows as list of dictionaries
        """
        if columns:
            columns_str = ", ".join(columns)
        else:
            columns_str = "*"
            
        select_query = f"SELECT {columns_str} FROM {table_name}"
        params = ()
        
        if conditions:
            where_clause = " AND ".join([f"{col} = %s" for col in conditions.keys()])
            select_query += f" WHERE {where_clause}"
            params = tuple(conditions.values())
            
        return self.execute_query(select_query, params)

    def update_rows(self, table_name: str, data: Dict[str, Any],
                   conditions: Optional[Dict[str, Any]] = None) -> int:
        """
        Update rows in a table.
        
        Args:
            table_name (str): Name of the table
            data (dict): Dictionary mapping column names to new values
            conditions (dict, optional): Dictionary mapping column names to values for WHERE clause
            
        Returns:
            int: Number of updated rows
        """
        set_clause = ", ".join([f"{col} = %s" for col in data.keys()])
        update_query = f"UPDATE {table_name} SET {set_clause}"
        params = list(data.values())
        
        if conditions:
            where_clause = " AND ".join([f"{col} = %s" for col in conditions.keys()])
            update_query += f" WHERE {where_clause}"
            params.extend(list(conditions.values()))
            
        try:
            return self.execute_update(update_query, tuple(params))
        except Error as e:
            print(f"Error updating rows in {table_name}: {e}")
            return 0

    def delete_rows(self, table_name: str, conditions: Optional[Dict[str, Any]] = None) -> int:
        """
        Delete rows from a table.
        
        Args:
            table_name (str): Name of the table
            conditions (dict, optional): Dictionary mapping column names to values for WHERE clause.
                                       If None, deletes all rows.
            
        Returns:
            int: Number of deleted rows
        """
        delete_query = f"DELETE FROM {table_name}"
        params = ()
        
        if conditions:
            where_clause = " AND ".join([f"{col} = %s" for col in conditions.keys()])
            delete_query += f" WHERE {where_clause}"
            params = tuple(conditions.values())
            
        try:
            return self.execute_update(delete_query, params)
        except Error as e:
            print(f"Error deleting rows from {table_name}: {e}")
            return 0

    def table_to_dataframe(self, table_name: str, 
                          conditions: Optional[Dict[str, Any]] = None) -> pd.DataFrame:
        """
        Convert a table or query result to a pandas DataFrame.
        
        Args:
            table_name (str): Name of the table
            conditions (dict, optional): Dictionary mapping column names to values for WHERE clause
            
        Returns:
            pd.DataFrame: DataFrame containing the table data
        """
        rows = self.select_rows(table_name, conditions)
        return pd.DataFrame(rows)

    def dataframe_to_table(self, df: pd.DataFrame, table_name: str, 
                          if_exists: str = 'replace') -> bool:
        """
        Write a pandas DataFrame to a database table.
        
        Args:
            df (pd.DataFrame): DataFrame to write
            table_name (str): Name of the table
            if_exists (str): What to do if table exists ('fail', 'replace', 'append')
            
        Returns:
            bool: True if successful, False otherwise
        """
        try:
            if not self.connection or not self.connection.is_connected():
                self.connect()
                
            df.to_sql(table_name, self.connection, if_exists=if_exists, index=False)
            return True
        except Exception as e:
            print(f"Error writing DataFrame to table {table_name}: {e}")
            return False


# Global instance for easy access
data_table_manager = DataTableManager()