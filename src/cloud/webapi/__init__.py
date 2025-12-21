#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

from flask import Flask
from .datacenter import datacenter_bp
from .computing import computing_bp
from .chaincode import chaincode_bp


def create_app():
    """Create and configure the Flask application."""
    app = Flask(__name__)
    
    # Register blueprints
    app.register_blueprint(datacenter_bp, url_prefix='/api/datacenter')
    app.register_blueprint(computing_bp, url_prefix='/api/computing')
    app.register_blueprint(chaincode_bp, url_prefix='/api/chaincode')
    
    return app