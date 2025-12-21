#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

from flask import Blueprint, jsonify, request
import uuid
from datetime import datetime

# Create blueprint
computing_bp = Blueprint('computing', __name__)

# Store job status
jobs = {}


@computing_bp.route('/moves/age-distribution', methods=['POST'])
def set_age_distribution_data():
    """Set age distribution data"""
    data = request.get_json()
    scenario_id = data.get('scenario_id', str(uuid.uuid4()))
    
    # Simulate data processing
    result = {
        'status': 'success',
        'message': 'Age distribution data uploaded successfully',
        'scenario_id': scenario_id,
        'timestamp': datetime.now().isoformat()
    }
    
    return jsonify(result)


@computing_bp.route('/moves/road-vmt', methods=['POST'])
def set_road_vmt_data():
    """Set road VMT data"""
    data = request.get_json()
    scenario_id = data.get('scenario_id', str(uuid.uuid4()))
    
    # Simulate data processing
    result = {
        'status': 'success',
        'message': 'Road VMT data uploaded successfully',
        'scenario_id': scenario_id,
        'timestamp': datetime.now().isoformat()
    }
    
    return jsonify(result)


@computing_bp.route('/moves/emission-factors', methods=['GET'])
def get_emission_factors():
    """Get emission factors"""
    scenario_id = request.args.get('scenario_id')
    
    # Simulate emission factor calculation results
    mock_ef_data = {
        '11MC': 0.85,
        '21LB': 0.75,
        '32LT': 0.92,
        '41MB': 0.78,
        '42HB': 1.25,
        '52MT': 1.45,
        '62HT': 1.65
    }
    
    result = {
        'status': 'success',
        'scenario_id': scenario_id,
        'emission_factors': mock_ef_data,
        'timestamp': datetime.now().isoformat()
    }
    
    return jsonify(result)


@computing_bp.route('/moves/run', methods=['POST'])
def run_moves():
    """Run MOVES model"""
    data = request.get_json()
    scenario_id = data.get('scenario_id', str(uuid.uuid4()))
    
    # Simulate execution process
    result = {
        'status': 'completed',
        'message': 'MOVES simulation completed successfully',
        'scenario_id': scenario_id,
        'execution_time': '2.5 seconds',
        'timestamp': datetime.now().isoformat()
    }
    
    return jsonify(result)


@computing_bp.route('/task', methods=['POST'])
def submit_task():
    """Submit computing task"""
    data = request.get_json()
    task_id = data.get('id', str(uuid.uuid4()))
    
    # Store task information
    jobs[task_id] = {
        'id': task_id,
        'status': data.get('执行状态', 'submitted'),
        'result': data.get('执行结果', ''),
        'created_at': datetime.now().isoformat()
    }
    
    result = {
        'status': 'success',
        'task_id': task_id,
        'message': 'Task submitted successfully'
    }
    
    return jsonify(result)


@computing_bp.route('/task/<task_id>', methods=['GET'])
def get_task_status(task_id):
    """Query task status"""
    task = jobs.get(task_id)
    
    if not task:
        return jsonify({
            'status': 'error',
            'message': 'Task not found'
        }), 404
    
    return jsonify({
        'status': 'success',
        'task': task
    })