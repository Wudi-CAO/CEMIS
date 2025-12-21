#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import logging
import config
import time
import requests
import pika

# Configure logging
logger = logging.getLogger(__name__)

# Global variables to store remote client instances
cloud_inst = None
api_client = None
mq_client = None

def get_api_client():
    global api_client
    
    try:
        if api_client is not None:
            logger.debug("Returning existing API client instance")
            return api_client
        
        logger.info("Creating new API client instance")
        # Using requests session for connection pooling and persistent connections
        api_client = requests.Session()
        
        # Set default headers
        api_client.headers.update({
            'User-Agent': 'CEMIS-Client/1.0',
            'Accept': 'application/json',
            'Content-Type': 'application/json'
        })
        
        # Set authentication if credentials are provided
        if config.DATACENTER_APP_ID and config.DATACENTER_APP_SECRET:
            api_client.auth = (config.DATACENTER_APP_ID, config.DATACENTER_APP_SECRET)
        
        logger.info("API client created successfully")
        return api_client
    except Exception as e:
        logger.error(f"Failed to create API client: {str(e)}")
        raise

def get_mq_client():
    global mq_client
    
    try:
        if mq_client is not None:
            logger.debug("Returning existing MQ client instance")
            return mq_client
        
        logger.info(f"Creating MQ client for {config.MQ_HOST}:{config.MQ_PORT}")
        
        # Create connection parameters
        credentials = pika.PlainCredentials('guest', 'guest') if not hasattr(config, 'MQ_USER') else \
                     pika.PlainCredentials(config.MQ_USER, config.MQ_PASSWORD)
        
        parameters = pika.ConnectionParameters(
            host=config.MQ_HOST,
            port=config.MQ_PORT,
            credentials=credentials,
            ssl_options=pika.SSLOptions() if hasattr(config, 'MQ_SSL') and config.MQ_SSL else None
        )
        
        # Create blocking connection
        mq_client = pika.BlockingConnection(parameters)
        logger.info("MQ client connected successfully")
        
        return mq_client
    except Exception as e:
        logger.error(f"Failed to create or connect MQ client: {str(e)}")
        raise