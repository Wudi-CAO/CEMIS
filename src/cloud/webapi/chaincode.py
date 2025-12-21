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
chaincode_bp = Blueprint('chaincode', __name__)

# Store transaction information
transactions = {}
pending_transactions = []


@chaincode_bp.route('/transaction', methods=['POST'])
def create_transaction():
    """Create blockchain transaction"""
    data = request.get_json()
    tx_id = str(uuid.uuid4())
    
    transaction = {
        'tx_id': tx_id,
        'type': data.get('type', 'unknown'),
        'payload': data.get('payload', {}),
        'status': 'pending',
        'created_at': datetime.now().isoformat()
    }
    
    transactions[tx_id] = transaction
    pending_transactions.append(tx_id)
    
    result = {
        'status': 'success',
        'tx_id': tx_id,
        'message': 'Transaction created successfully'
    }
    
    return jsonify(result)


@chaincode_bp.route('/transaction/<tx_id>', methods=['GET'])
def get_transaction_status(tx_id):
    """Query transaction status"""
    transaction = transactions.get(tx_id)
    
    if not transaction:
        return jsonify({
            'status': 'error',
            'message': 'Transaction not found'
        }), 404
    
    return jsonify({
        'status': 'success',
        'transaction': transaction
    })


@chaincode_bp.route('/transaction/submit', methods=['POST'])
def submit_transaction():
    """Submit transaction to blockchain"""
    data = request.get_json()
    
    # If a single transaction is passed
    if 'tx_id' in data:
        tx_id = data['tx_id']
        if tx_id in transactions:
            transactions[tx_id]['status'] = 'committed'
            transactions[tx_id]['committed_at'] = datetime.now().isoformat()
            if tx_id in pending_transactions:
                pending_transactions.remove(tx_id)
            
            result = {
                'status': 'success',
                'tx_id': tx_id,
                'message': 'Transaction committed successfully'
            }
        else:
            return jsonify({
                'status': 'error',
                'message': 'Transaction not found'
            }), 404
    # If a transaction list is passed
    elif 'transactions' in data:
        committed_txs = []
        for tx_data in data['transactions']:
            tx_id = tx_data.get('tx_id')
            if tx_id and tx_id in transactions:
                transactions[tx_id]['status'] = 'committed'
                transactions[tx_id]['committed_at'] = datetime.now().isoformat()
                if tx_id in pending_transactions:
                    pending_transactions.remove(tx_id)
                committed_txs.append(tx_id)
        
        result = {
            'status': 'success',
            'committed_transactions': committed_txs,
            'message': f'{len(committed_txs)} transactions committed successfully'
        }
    else:
        return jsonify({
            'status': 'error',
            'message': 'Invalid request format'
        }), 400
    
    return jsonify(result)


@chaincode_bp.route('/transaction/pending', methods=['GET'])
def get_pending_transactions():
    """Get pending transaction list"""
    pending_txs = [transactions[tx_id] for tx_id in pending_transactions]
    
    return jsonify({
        'status': 'success',
        'pending_transactions': pending_txs,
        'count': len(pending_txs)
    })