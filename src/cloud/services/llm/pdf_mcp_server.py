#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""
NAQ PDF MCP service implementation (SSE version)
Compliant with MCP standard protocol
"""

import os
import logging
import asyncio
import pandas as pd
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, asdict
from mcp.server import Server
from mcp.server.sse import SseServerTransport
from mcp.types import (
    Tool,
    TextContent,
    ImageContent,
    EmbeddedResource,
    Prompt,
    PromptArgument
)
from starlette.applications import Starlette
from starlette.routing import Route, Mount
from starlette.responses import Response
import uvicorn
import mysql.connector
from config import DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class NAQPDFMCPService:
    def __init__(self):
        self.server = Server("naq-pdf-mcp-server-sse")
        self._register_tools()
        
        # Set tool information
        self.tools = [
            Tool(name="analyze_pdf", description="Analyze PDF document structure, return page count, text and image information", inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "PDF file path"
                    }
                },
                "required": ["file_path"]
            }),
            Tool(name="detect_pdf_tables", description="Detect tables in PDF and return table information", inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "PDF file path"
                    },
                    "page_number": {
                        "type": "integer",
                        "description": "Page number (optional)"
                    }
                },
                "required": ["file_path"]
            }),
            Tool(name="extract_pdf_table", description="Extract data from specified table in PDF", inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "PDF file path"
                    },
                    "page_number": {
                        "type": "integer",
                        "description": "Page number"
                    },
                    "table_index": {
                        "type": "integer",
                        "description": "Table index"
                    }
                },
                "required": ["file_path", "page_number", "table_index"]
            }),
            Tool(name="export_pdf_table_to_csv", description="Export extracted table data to CSV file", inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "PDF file path"
                    },
                    "page_number": {
                        "type": "integer",
                        "description": "Page number"
                    },
                    "table_index": {
                        "type": "integer",
                        "description": "Table index"
                    },
                    "output_dir": {
                        "type": "string",
                        "description": "Output directory"
                    }
                },
                "required": ["file_path", "page_number", "table_index"]
            }),
            Tool(name="export_pdf_table_to_db", description="Export extracted table data to MySQL database", inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "PDF file path"
                    },
                    "page_number": {
                        "type": "integer",
                        "description": "Page number"
                    },
                    "table_index": {
                        "type": "integer",
                        "description": "Table index"
                    },
                    "table_name": {
                        "type": "string",
                        "description": "Database table name"
                    }
                },
                "required": ["file_path", "page_number", "table_index", "table_name"]
            })
        ]
        
        # Register tools
        for tool in self.tools:
            logger.info(f"Registering tool: {tool.name} - {tool.description}")

    def _register_tools(self):
        """Register all available tools"""
        logger.info("Starting tool registration...")
        
        # Analyze PDF document structure
        @self.server.call_tool()
        async def analyze_pdf(file_path: str) -> list:
            """Analyze PDF document structure, return page count, text and image information"""
            try:
                import fitz  # PyMuPDF
                
                if not os.path.exists(file_path):
                    raise Exception(f"File does not exist: {file_path}")
                
                doc = fitz.open(file_path)
                info = {
                    "page_count": len(doc),
                    "metadata": doc.metadata,
                    "outline": doc.get_toc()
                }
                
                # Get text and image count for each page
                pages_info = []
                for page_num in range(len(doc)):
                    page = doc.load_page(page_num)
                    text = page.get_text()
                    image_list = page.get_images()
                    pages_info.append({
                        "page": page_num + 1,
                        "text_length": len(text),
                        "image_count": len(image_list)
                    })
                
                doc.close()
                
                result = {
                    "document_info": info,
                    "pages_info": pages_info
                }
                
                return [TextContent(type="text", text=f"PDF analysis result: {result}")]
            except ImportError:
                raise Exception("Missing PyMuPDF library, please install: pip install PyMuPDF")
            except Exception as e:
                raise Exception(f"Failed to analyze PDF: {str(e)}")
        
        # Detect tables in PDF
        @self.server.call_tool()
        async def detect_pdf_tables(file_path: str, page_number: Optional[int] = None) -> list:
            """Detect tables in PDF and return table information"""
            try:
                import fitz  # PyMuPDF
                import pandas as pd
                
                if not os.path.exists(file_path):
                    raise Exception(f"File does not exist: {file_path}")
                
                doc = fitz.open(file_path)
                
                # If page number is specified, only process that page
                if page_number:
                    pages = [min(page_number, len(doc)) - 1]
                else:
                    pages = range(len(doc))
                
                all_tables = []
                for page_num in pages:
                    page = doc.load_page(page_num)
                    tabs = page.find_tables()
                    
                    page_tables = []
                    for i, tab in enumerate(tabs):
                        table_data = tab.extract()
                        if table_data:
                            df = pd.DataFrame(table_data[1:], columns=table_data[0])
                            page_tables.append({
                                "page": page_num + 1,
                                "table_index": i + 1,
                                "rows": len(table_data),
                                "columns": len(table_data[0]) if table_data else 0,
                                "data": table_data
                            })
                    
                    all_tables.extend(page_tables)
                
                doc.close()
                
                return [TextContent(type="text", text=f"Detected tables: {all_tables}")]
            except ImportError:
                raise Exception("Missing required libraries, please install: pip install PyMuPDF pandas")
            except Exception as e:
                raise Exception(f"Failed to detect PDF tables: {str(e)}")
        
        # Extract specified table data from PDF
        @self.server.call_tool()
        async def extract_pdf_table(file_path: str, page_number: int, table_index: int) -> list:
            """Extract data from specified table in PDF"""
            try:
                import fitz  # PyMuPDF
                import pandas as pd
                
                if not os.path.exists(file_path):
                    raise Exception(f"File does not exist: {file_path}")
                
                doc = fitz.open(file_path)
                
                if page_number > len(doc) or page_number < 1:
                    raise Exception(f"Page number out of range: {page_number}")
                
                page = doc.load_page(page_number - 1)
                tabs = page.find_tables()
                
                if table_index > len(tabs) or table_index < 1:
                    raise Exception(f"Table index out of range: {table_index}")
                
                tab = tabs[table_index - 1]
                table_data = tab.extract()
                
                if not table_data:
                    raise Exception("Unable to extract table data")
                
                df = pd.DataFrame(table_data[1:], columns=table_data[0])
                csv_data = df.to_csv(index=False)
                
                doc.close()
                
                return [TextContent(type="text", text=csv_data)]
            except ImportError:
                raise Exception("Missing required libraries, please install: pip install PyMuPDF pandas")
            except Exception as e:
                raise Exception(f"Failed to extract PDF table: {str(e)}")
        
        # Export extracted table data to CSV file
        @self.server.call_tool()
        async def export_pdf_table_to_csv(file_path: str, page_number: int, table_index: int, output_dir: str = ".") -> list:
            """Export extracted table data to CSV file"""
            try:
                import fitz  # PyMuPDF
                import pandas as pd
                import os
                
                if not os.path.exists(file_path):
                    raise Exception(f"File does not exist: {file_path}")
                
                # Ensure output directory exists
                os.makedirs(output_dir, exist_ok=True)
                
                doc = fitz.open(file_path)
                
                if page_number > len(doc) or page_number < 1:
                    raise Exception(f"Page number out of range: {page_number}")
                
                page = doc.load_page(page_number - 1)
                tabs = page.find_tables()
                
                if table_index > len(tabs) or table_index < 1:
                    raise Exception(f"Table index out of range: {table_index}")
                
                tab = tabs[table_index - 1]
                table_data = tab.extract()
                
                if not table_data:
                    raise Exception("Unable to extract table data")
                
                df = pd.DataFrame(table_data[1:], columns=table_data[0])
                
                # Generate output filename
                base_name = os.path.splitext(os.path.basename(file_path))[0]
                output_file = os.path.join(output_dir, f"{base_name}_page{page_number}_table{table_index}.csv")
                
                # Save as CSV file
                df.to_csv(output_file, index=False, encoding='utf-8')
                
                doc.close()
                
                return [TextContent(type="text", text=f"Table successfully exported to: {output_file}")]
            except ImportError:
                raise Exception("Missing required libraries, please install: pip install PyMuPDF pandas")
            except Exception as e:
                raise Exception(f"Failed to export PDF table: {str(e)}")
        
        # Export extracted table data to MySQL database
        @self.server.call_tool()
        async def export_pdf_table_to_db(file_path: str, page_number: int, table_index: int, table_name: str) -> list:
            """Export extracted table data to MySQL database"""
            try:
                import fitz  # PyMuPDF
                import pandas as pd
                
                if not os.path.exists(file_path):
                    raise Exception(f"File does not exist: {file_path}")
                
                doc = fitz.open(file_path)
                
                if page_number > len(doc) or page_number < 1:
                    raise Exception(f"Page number out of range: {page_number}")
                
                page = doc.load_page(page_number - 1)
                tabs = page.find_tables()
                
                if table_index > len(tabs) or table_index < 1:
                    raise Exception(f"Table index out of range: {table_index}")
                
                tab = tabs[table_index - 1]
                table_data = tab.extract()
                
                if not table_data:
                    raise Exception("Unable to extract table data")
                
                df = pd.DataFrame(table_data[1:], columns=table_data[0])
                
                # Connect to MySQL database
                conn = mysql.connector.connect(
                    host=DB_HOST,
                    port=DB_PORT,
                    user=DB_USER,
                    password=DB_PASSWORD,
                    database=DB_NAME
                )
                
                cursor = conn.cursor()
                
                # Create table if not exists
                # Generate column definitions based on DataFrame columns
                columns = []
                for col in df.columns:
                    # Simple approach: treat all columns as VARCHAR(255)
                    # In production, you might want to infer better data types
                    columns.append(f"`{col}` VARCHAR(255)")
                
                columns_def = ", ".join(columns)
                create_table_sql = f"CREATE TABLE IF NOT EXISTS `{table_name}` ({columns_def})"
                cursor.execute(create_table_sql)
                
                # Insert data
                # Generate placeholders for INSERT statement
                placeholders = ", ".join(["%s"] * len(df.columns))
                insert_sql = f"INSERT INTO `{table_name}` VALUES ({placeholders})"
                
                # Convert DataFrame to list of tuples
                data_tuples = [tuple(row) for row in df.values]
                
                cursor.executemany(insert_sql, data_tuples)
                conn.commit()
                
                # Close connections
                cursor.close()
                conn.close()
                doc.close()
                
                return [TextContent(type="text", text=f"Table successfully exported to database table: {table_name}")]
            except ImportError:
                raise Exception("Missing required libraries, please install: pip install PyMuPDF pandas mysql-connector-python")
            except Exception as e:
                raise Exception(f"Failed to export PDF table to database: {str(e)}")
        
        logger.info("Tool registration completed")

    async def create_app(self):
        """Create Starlette application"""
        # Create SSE transport layer
        sse = SseServerTransport("/messages/")
        
        # Define SSE handler function
        async def handle_sse(request):
            # Get session_id from query parameters, generate one if not exists
            session_id = request.query_params.get("session_id")
            if not session_id:
                import uuid
                session_id = str(uuid.uuid4())
            
            # Add session_id to scope
            request.scope["session_id"] = session_id
            
            async with sse.connect_sse(
                request.scope, request.receive, request._send
            ) as streams:
                await self.server.run(
                    streams[0], streams[1], self.server.create_initialization_options()
                )
            # Return empty response to avoid NoneType error
            return Response()

        # Create routes
        routes = [
            Route("/sse", endpoint=handle_sse, methods=["GET"]),
            Mount("/messages/", app=sse.handle_post_message),
        ]
        
        # Create Starlette application
        app = Starlette(routes=routes)
        return app

    def run(self, host: str = "localhost", port: int = 8081):
        """Run MCP service"""
        # Add debug information
        logger.info("NAQ PDF MCP service is starting...")
        logger.info(f"Number of registered tools: {len(self.tools)}")
        for tool in self.tools:
            logger.info(f"Registered tool: {tool.name} - {tool.description}")
        
        # Create application
        app = asyncio.run(self.create_app())
        
        # Start server
        logger.info(f"Starting SSE server at {host}:{port}...")
        uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    logger.info("Initializing NAQ PDF MCP service (SSE version)...")
    service = NAQPDFMCPService()
    logger.info("Service initialization completed, starting...")
    service.run()