#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import json
import re

"""
Due to JSON specification, numeric keys must be quoted, so we need to restore all numeric keys to their original form.
"""

def _is_numeric_string(s):
    """
    Check if a string represents a number
    """
    if not isinstance(s, str):
        return False
    
    # Integer pattern (including negative numbers)
    if re.match(r'^-?\d+$', s):
        return True
    
    # Float pattern (including scientific notation)
    try:
        float(s)
        return True
    except ValueError:
        return False

def _convert_string_to_number(s):
    """
    Safely convert string to number
    """
    if re.match(r'^-?\d+$', s):
        return int(s)
    else:
        float_val = float(s)
        # If it's a float representing an integer, return integer
        if float_val.is_integer():
            return int(float_val)
        return float_val

def restore_all_numeric_keys(data):
    """
    Restore numeric keys at all levels
    """
    if isinstance(data, dict):
        restored = {}
        for key, value in data.items():
            # Convert key
            new_key = key
            if _is_numeric_string(key):
                new_key = _convert_string_to_number(key)
            
            # Recursively process values
            restored[new_key] = restore_all_numeric_keys(value)
        return restored
    elif isinstance(data, list):
        # Recursively process each element in the list
        return [restore_all_numeric_keys(item) for item in data]
    else:
        # Return primitive data types directly
        return data