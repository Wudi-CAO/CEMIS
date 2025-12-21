#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""


import os
import sys

# Add the project root directory to Python path
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "./", "src"))

from emi.road import calc_road_emi

def main():
    print("-"*100)
    print("start emi calculation instance...")
    
    calc_road_emi()
    

if __name__ == '__main__':
    main()