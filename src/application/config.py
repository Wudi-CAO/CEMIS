#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

# Configuration file for the carbon emission modeling system

import os

# Datacenter configuration; the environment lets a deployment point the SDK at
# another server without editing this file
DATACENTER_REMOTE_HOST = os.environ.get("CEMIS_DATACENTER_HOST",
                                        "http://127.0.0.1:5000")  # Local CEMIS web API server
DATACENTER_APP_ID = os.environ.get("CEMIS_APP_ID", "your_app_id_here")
DATACENTER_APP_SECRET = os.environ.get("CEMIS_APP_SECRET", "your_app_secret_here")

# Computing (CaaS) and chaincode endpoints; empty means reuse the datacenter host
COMPUTING_REMOTE_HOST = os.environ.get("CEMIS_COMPUTING_HOST", DATACENTER_REMOTE_HOST)
CHAINCODE_REMOTE_HOST = os.environ.get("CEMIS_CHAINCODE_HOST", DATACENTER_REMOTE_HOST)

# Default values for various parameters
DEFAULT_SCENARIO_ID = "default_scenario"
