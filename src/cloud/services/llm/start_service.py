#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""
Startup script for launching both PDF MCP service and Agent UI
"""

import subprocess
import sys
import time
import os

def main():
    # Get current directory
    current_dir = os.path.dirname(os.path.abspath(__file__))
    
    # Start MCP service
    print("Starting PDF MCP service...")
    mcp_process = subprocess.Popen([
        sys.executable, 
        os.path.join(current_dir, "pdf_mcp_server.py")
    ], cwd=current_dir)
    
    # Wait a few seconds for MCP service to start
    print("Waiting for MCP service to start...")
    time.sleep(5)
    
    # Check if MCP service started successfully
    if mcp_process.poll() is not None:
        print("Failed to start MCP service!")
        return 1
    
    print("PDF MCP service started")
    
    # Start Agent UI
    print("Starting Agent UI...")
    agent_process = subprocess.Popen([
        sys.executable, 
        os.path.join(current_dir, "agent_pdf_mcp.py")
    ], cwd=current_dir)
    
    print("Agent UI started")
    print("Please visit http://localhost:7863 to use the PDF parsing functionality")
    print("Press Ctrl+C to stop all services")
    
    try:
        # Wait for either process to finish
        while True:
            if mcp_process.poll() is not None:
                print("MCP service stopped")
                break
            if agent_process.poll() is not None:
                print("Agent UI stopped")
                break
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopping all services...")
        mcp_process.terminate()
        agent_process.terminate()
        mcp_process.wait()
        agent_process.wait()
        print("All services stopped")

if __name__ == "__main__":
    sys.exit(main())