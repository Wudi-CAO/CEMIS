#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

from typing import Dict

def normalize(data: Dict, by: str) -> Dict:
    normalized = {}
    for key, value in data.items():
        if isinstance(key, tuple):
            group = "default_group"
        else:
            group = str(key)
            
        if group not in normalized:
            normalized[group] = []
        normalized[group].append(value)
        
    return {k: sum(v) / len(v) if v else 0 for k, v in normalized.items()}

def aggregate(data: Dict, by: list) -> Dict:
    aggregated = {}
    for key, value in data.items():
        if isinstance(key, tuple):
            try:
                group_key = tuple(key[i] for i in by if i < len(key))
            except (TypeError, IndexError):
                group_key = ("default",)
        else:
            group_key = ("default",)
            
        if group_key not in aggregated:
            aggregated[group_key] = 0
        aggregated[group_key] += value
        
    return aggregated