#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import logging
import time
import sys
import os

if __name__ == "__main__":
    sys.path.insert(
        0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src")
    )

from utils.remote import get_api_client
from enum import Enum


class LoggerLevel(Enum):
    """
    Log level enumeration
    """

    DEBUG = "DEBUG"
    INFO = "INFO"
    ERROR = "ERROR"

    def __str__(self):
        return self.value


class RemoteLogger:
    """
    Simplified DC logger class
    """

    def __init__(self):
        self.remote = get_api_client()
        # Initialize local logger
        self.local_logger = logging.getLogger(__name__)
        if not self.local_logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
            handler.setFormatter(formatter)
            self.local_logger.addHandler(handler)
            self.local_logger.setLevel(logging.INFO)

    def _print_to_dc(self, jobid, message, level):
        """
        Send message to DC interface

        Args:
            jobid (str): Job ID
            message (str): Message to send
            level (str): Message level
        """
        try:
            # Log locally first
            log_method = getattr(self.local_logger, level.lower(), self.local_logger.info)
            log_method(f"[Job: {jobid}] {message}")
            
            # Then send to remote system
            self.remote.put(
                apipath="/log",
                data={
                    "jobid": jobid,
                    "level": str(level),
                    "message": message,
                    "timestamp": time.time(),
                },
            )
        except Exception as e:
            # If remote logging fails, still log locally
            self.local_logger.error(f"Failed to send log to DC for job {jobid}: {str(e)}")
            self.local_logger.info(f"[Job: {jobid}] {message}")  # Fallback to local logging

    def print(self, jobid, message, level: LoggerLevel = LoggerLevel.INFO):
        """
        Print log message

        Args:
            jobid (str): Job ID
            message (str): Message to print
            level (LoggerLevel): Log level (default: INFO)
        """
        self._print_to_dc(jobid, message, level.value)

    def debug(self, jobid, message):
        """
        Print debug log message

        Args:
            jobid (str): Job ID
            message (str): Debug message to print
        """
        self._print_to_dc(jobid, message, LoggerLevel.DEBUG.value)

    def info(self, jobid, message):
        """
        Print info log message

        Args:
            jobid (str): Job ID
            message (str): Info message to print
        """
        self._print_to_dc(jobid, message, LoggerLevel.INFO.value)

    def error(self, jobid, message):
        """
        Print error log message

        Args:
            jobid (str): Job ID
            message (str): Error message to print
        """
        self._print_to_dc(jobid, message, LoggerLevel.ERROR.value)