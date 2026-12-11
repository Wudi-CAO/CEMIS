#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""Web API server for CEMIS."""

import os
import sys

# Add the project root directory to Python path
current_dir = os.path.dirname(os.path.abspath(__file__))
cloud_dir = os.path.join(current_dir, '..')
sys.path.insert(0, os.path.abspath(cloud_dir))

from webapi import create_app
from config import API_DEBUG, API_PORT

def main():
    """Main entry point for the web API server."""
    app = create_app()
    app.run(host='0.0.0.0', port=API_PORT, debug=API_DEBUG)

if __name__ == '__main__':
    main()