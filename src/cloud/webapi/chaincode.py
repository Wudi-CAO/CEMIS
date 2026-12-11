#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""Chaincode endpoints, backed by the ledger store.

The mock chaincode used to keep its transaction log in two module level
containers, which meant a restart erased the ledger and two API processes each
believed in a different chain. The store gives the simulation an ordering that
every process agrees on (``block_index``) and lets a client resubmit the same
transaction without duplicating it (``idempotency_key``).

It is still a transaction log, not a Fabric world state: see the note in
``services.store.ledger``.
"""

import logging
import uuid

from flask import Blueprint, jsonify, request

from services.store import LedgerRepository, PENDING

# Create blueprint
chaincode_bp = Blueprint('chaincode', __name__)
logger = logging.getLogger(__name__)


def ledger():
    """Ledger repository bound to the configured database."""
    return LedgerRepository()


def _tx_type(data):
    """Transaction type under either spelling used by the clients."""
    return data.get('transaction_type') or data.get('type') or 'unknown'


def _payload(data):
    """Transaction body under either spelling used by the clients."""
    return data.get('data', data.get('payload', {}))


@chaincode_bp.route('/transaction', methods=['POST'])
def create_transaction():
    """Create blockchain transaction (recorded as pending)"""
    data = request.get_json(silent=True) or {}
    record = ledger().create_pending(
        _tx_type(data), _payload(data),
        tx_id=data.get('tx_id'),
        source=data.get('source', 'api'),
        idempotency_key=data.get('idempotency_key'))

    result = {
        'status': 'success',
        'tx_id': record['tx_id'],
        'transaction': record,
        'message': 'Transaction created successfully'
    }

    return jsonify(result)


@chaincode_bp.route('/transaction/<tx_id>', methods=['GET'])
def get_transaction_status(tx_id):
    """Query transaction status"""
    transaction = ledger().get(tx_id)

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
    """Commit previously created transactions to the ledger"""
    data = request.get_json(silent=True) or {}

    # If a single transaction is passed
    if 'tx_id' in data:
        outcome = ledger().commit_ids([data['tx_id']])
        if not outcome['committed']:
            return jsonify({
                'status': 'error',
                'message': 'Transaction not found or already committed'
            }), 404

        result = {
            'status': 'success',
            'tx_id': data['tx_id'],
            'block_index': outcome['block_index'],
            'message': 'Transaction committed successfully'
        }
    # If a transaction list is passed
    elif 'transactions' in data:
        tx_ids = [tx.get('tx_id') for tx in data['transactions'] if tx.get('tx_id')]
        outcome = ledger().commit_ids(tx_ids)
        result = {
            'status': 'success',
            'committed_transactions': outcome['committed'],
            'block_index': outcome['block_index'],
            'message': f'{len(outcome["committed"])} transactions committed successfully'
        }
        ignored = len(tx_ids) - len(outcome['committed'])
        if ignored:
            result['ignored'] = ignored
    else:
        return jsonify({
            'status': 'error',
            'message': 'Invalid request format'
        }), 400

    return jsonify(result)


@chaincode_bp.route('/transaction/pending', methods=['GET'])
def get_pending_transactions():
    """Get pending transaction list"""
    pending_txs = ledger().pending()

    return jsonify({
        'status': 'success',
        'pending_transactions': pending_txs,
        'count': len(pending_txs)
    })


@chaincode_bp.route('/submitTransaction', methods=['POST'])
def submit_transaction_direct():
    """Commit full transaction objects queued by the SDK directly to the ledger"""
    data = request.get_json(silent=True) or {}

    # Accept a single transaction or a {'transactions': [...]} batch
    if 'transactions' in data and isinstance(data['transactions'], list):
        txs = data['transactions']
    elif 'tx_id' in data or 'transaction_type' in data:
        txs = [data]
    else:
        return jsonify({
            'status': 'error',
            'message': 'Invalid request format: expected a transaction or {"transactions": [...]}'
        }), 400

    for tx in txs:
        if not isinstance(tx, dict):
            return jsonify({'status': 'error', 'message': 'Transactions must be objects'}), 400
        # A missing identifier is assigned here so that the response can name every
        # committed transaction even when the SDK did not generate one.
        tx.setdefault('tx_id', str(uuid.uuid4()))

    outcome = ledger().submit(txs, source=data.get('source', 'sdk'))
    committed = outcome['committed']

    return jsonify({
        'status': 'success',
        'committed_transactions': committed,
        'duplicates': outcome['duplicates'],
        'unchanged': outcome['unchanged'],
        'block_index': outcome['block_index'],
        'count': len(committed),
        'message': f'{len(committed)} transaction(s) committed successfully'
    })


@chaincode_bp.route('/transactions', methods=['GET'])
def list_transactions():
    """List ledger transactions, newest first is not implied: order is log order."""
    tx_type = request.args.get('type')
    status = request.args.get('status')
    limit = request.args.get('limit', type=int)
    offset = request.args.get('offset', type=int) or 0
    store = ledger()
    items = store.list(tx_type=tx_type, status=status, limit=limit, offset=offset)

    return jsonify({
        'status': 'success',
        'transactions': items,
        'count': len(items),
        'total': store.count(status=status),
        'type_filter': tx_type,
        'status_filter': status,
        'offset': offset
    })


@chaincode_bp.route('/blocks', methods=['GET'])
def list_blocks():
    """Mock blocks: every commit call grouped one block."""
    limit = request.args.get('limit', 20, type=int)
    store = ledger()
    blocks = store.blocks(limit=limit)
    height = blocks[-1]['block_index'] if blocks else 0

    return jsonify({
        'status': 'success',
        'blocks': blocks,
        'height': height,
        'committed': store.count(status='committed'),
        'pending': store.count(status=PENDING),
        'total': store.count()
    })
