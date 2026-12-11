#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""CaaS endpoints: sector calculations driven through the shared job store.

Nothing about a job is kept in this process. Submitting writes one row and wakes
the workers, and reading a job reads that row, so several API processes can serve
the same clients and the calculation itself runs in a worker process
(``src/cloud/run/calc_worker.py``) that may live on another host.
"""

import logging
import uuid

from flask import Blueprint, jsonify, request

from services.calc import sectors
from services.queue import build_notifier
from services.store import (
    JobRepository,
    WorkerRepository,
    QUEUED,
    RUNNING,
    COMPLETED,
    FAILED,
)

# Create blueprint
computing_bp = Blueprint('computing', __name__)
logger = logging.getLogger(__name__)

# Repository root, kept importable for callers that used the old module constant
NEW_ROOT = sectors.NEW_ROOT

_notifier = None


def get_notifier():
    """Process wide notification channel used to wake idle workers."""
    global _notifier
    if _notifier is None:
        _notifier = build_notifier()
    return _notifier


def job_store():
    """Job repository bound to the configured database."""
    return JobRepository()


def _public(job):
    """Job row as returned to clients.

    The absolute log path stays server side; clients follow up with a poll and get
    the captured tail of that log instead.
    """
    if not job:
        return None
    payload = {key: value for key, value in job.items() if key != 'log_path'}
    payload.setdefault('result', job.get('tail_log') or job.get('error') or '')
    return payload


def _as_int(value, default, minimum=None, maximum=None):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    if minimum is not None:
        number = max(minimum, number)
    if maximum is not None:
        number = min(maximum, number)
    return number


# -----------------------------------------------------------------------------
# Sector calculation registry (CaaS)


@computing_bp.route('/calc/sectors', methods=['GET'])
def list_calc_sectors():
    """List supported sector calculations with default parameters"""
    return jsonify({
        'status': 'success',
        'sectors': sectors.describe_sectors(),
        'queue': job_store().stats(),
        'notification': get_notifier().name,
    })


@computing_bp.route('/calc/<sector>', methods=['POST'])
def submit_calc_task(sector):
    """Submit a sector emission calculation job.

    The job is only enqueued here. A worker claims it, runs the calculation module
    and writes the outcome back, so the response reports ``queued`` rather than a
    fabricated ``running`` state.
    """
    if sector not in sectors.SECTOR_JOBS:
        return jsonify({
            'status': 'error',
            'message': f"Unknown sector '{sector}'",
            'supported': sectors.known_sectors(),
        }), 404

    body = request.get_json(silent=True) or {}
    overrides = body.get('params') or {}
    job_id = str(body.get('id') or '').strip() or str(uuid.uuid4())

    repo = job_store()
    existing = repo.get(job_id)
    if existing:
        # A caller supplied id makes resubmits idempotent instead of duplicating
        # an expensive calculation.
        return jsonify({
            'status': 'success',
            'task_id': job_id,
            'sector': sector,
            'job_status': existing['status'],
            'deduplicated': True,
            'message': f'{sector} job {job_id} already exists',
        })

    try:
        cmd, final_args = sectors.build_command(sector, overrides, job_id)
    except KeyError as e:
        return jsonify({'status': 'error', 'message': f'Bad sector definition: {e}'}), 500

    try:
        sectors.prepare_outputs(final_args)
    except OSError as e:
        return jsonify({'status': 'error', 'message': f'Cannot create output directory: {e}'}), 500

    try:
        repo.create(
            job_id, sector, sectors.SECTOR_JOBS[sector]['module'],
            params=final_args, command=cmd,
            result_paths=sectors.result_paths(sector, final_args),
            log_path=sectors.log_path(sector, job_id),
            priority=_as_int(body.get('priority'), 100, 0, 1000),
            max_attempts=_as_int(body.get('max_attempts'), 0, 1),
        )
    except Exception as e:  # pragma: no cover - store specific
        logger.exception("Could not enqueue %s job", sector)
        return jsonify({'status': 'error', 'message': f'Failed to enqueue job: {e}'}), 500

    get_notifier().notify(job_id, sector)
    logger.info("Enqueued %s job %s", sector, job_id)

    return jsonify({
        'status': 'success',
        'task_id': job_id,
        'sector': sector,
        'module': sectors.SECTOR_JOBS[sector]['module'],
        'job_status': QUEUED,
        'params': final_args,
        'message': f'{sector} calculation submitted',
    })


@computing_bp.route('/calc/jobs', methods=['GET'])
def list_calc_jobs():
    """Recent jobs, filterable by sector and status."""
    repo = job_store()
    limit = _as_int(request.args.get('limit'), 50, 1, 500)
    offset = _as_int(request.args.get('offset'), 0, 0)
    jobs = [_public(job) for job in repo.list(
        status=request.args.get('status'),
        sector=request.args.get('sector'),
        limit=limit, offset=offset)]
    return jsonify({
        'status': 'success',
        'jobs': jobs,
        'counts': repo.stats(),
        'limit': limit,
        'offset': offset,
    })


@computing_bp.route('/calc/workers', methods=['GET'])
def list_calc_workers():
    """Which workers are alive and how much each of them has processed."""
    live_within = _as_int(request.args.get('live_within'), 120, 1)
    rows = WorkerRepository().list(live_within=live_within)
    return jsonify({
        'status': 'success',
        'live_within': live_within,
        'workers': rows,
        'queue': job_store().stats(),
    })


@computing_bp.route('/calc/reap', methods=['POST'])
def reap_stale_jobs():
    """Return jobs whose owner stopped heartbeating to the queue.

    Workers do this themselves on a schedule; the endpoint exists so an operator
    can recover immediately after killing a worker, without waiting for the lease
    to expire on its own.
    """
    result = job_store().requeue_expired()
    return jsonify({'status': 'success', **result})


# -----------------------------------------------------------------------------
# MOVES calculation endpoints (mock)

MOCK_EMISSION_FACTORS = {
    '11MC': 0.85,
    '21LB': 0.75,
    '32LT': 0.92,
    '41MB': 0.78,
    '42HB': 1.25,
    '52MT': 1.45,
    '62HT': 1.65,
}


@computing_bp.route('/moves/age-distribution', methods=['POST'])
def set_age_distribution_data():
    """Set age distribution data"""
    data = request.get_json(silent=True) or {}
    scenario_id = data.get('scenario_id', str(uuid.uuid4()))

    result = {
        'status': 'success',
        'message': 'Age distribution data uploaded successfully',
        'scenario_id': scenario_id,
        'inputs_received': sorted(k for k in data.keys() if k != 'scenario_id'),
    }
    return jsonify(result)


@computing_bp.route('/moves/road-vmt', methods=['POST'])
def set_road_vmt_data():
    """Set road VMT data"""
    data = request.get_json(silent=True) or {}
    scenario_id = data.get('scenario_id', str(uuid.uuid4()))

    result = {
        'status': 'success',
        'message': 'Road VMT data uploaded successfully',
        'scenario_id': scenario_id,
        'inputs_received': sorted(k for k in data.keys() if k != 'scenario_id'),
    }
    return jsonify(result)


@computing_bp.route('/moves/emission-factors', methods=['GET'])
def get_emission_factors():
    """Get emission factors"""
    scenario_id = request.args.get('scenario_id')

    result = {
        'status': 'success',
        'scenario_id': scenario_id,
        'emission_factors': MOCK_EMISSION_FACTORS,
    }
    return jsonify(result)


@computing_bp.route('/moves/emission-factors', methods=['POST'])
def post_emission_factors():
    """Get emission factors with full input payload in request body"""
    data = request.get_json(silent=True) or {}
    scenario_id = data.get('scenario_id', str(uuid.uuid4()))

    result = {
        'status': 'success',
        'scenario_id': scenario_id,
        'emission_factors': MOCK_EMISSION_FACTORS,
        'inputs_received': sorted(k for k in data.keys() if k != 'scenario_id'),
    }
    return jsonify(result)


@computing_bp.route('/moves/run', methods=['POST'])
def run_moves():
    """Run MOVES model (mock, recorded as a finished job)"""
    data = request.get_json(silent=True) or {}
    scenario_id = data.get('scenario_id', str(uuid.uuid4()))
    task_id = str(uuid.uuid4())

    job_store().record_completed(
        task_id, 'moves', 'MOVES (mock)',
        params={'scenario_id': scenario_id, 'emission_factors': MOCK_EMISSION_FACTORS},
        tail_log='MOVES simulation completed successfully')

    result = {
        'status': 'completed',
        'message': 'MOVES simulation completed successfully',
        'task_id': task_id,
        'scenario_id': scenario_id,
        'execution_time': '2.5 seconds',
    }
    return jsonify(result)


# -----------------------------------------------------------------------------
# Generic task endpoints


@computing_bp.route('/task', methods=['POST', 'PUT'])
def submit_task():
    """Submit or update a computing task reported by an external worker.

    ``PUT`` is accepted because the legacy RabbitMQ workers report their outcome
    that way, and both spellings of the status keys are read because older
    clients send Chinese field names.
    """
    data = request.get_json(silent=True) or {}
    task_id = str(data.get('id') or '').strip() or str(uuid.uuid4())
    status = (data.get('Execution Status') or data.get('执行状态')
              or data.get('status') or 'submitted')
    outcome = (data.get('Execution Result') or data.get('执行结果')
               or data.get('result') or '')

    job = job_store().report(task_id, status, outcome,
                             sector=data.get('sector', 'task'),
                             module=data.get('module', 'client report'))
    return jsonify({
        'status': 'success',
        'task_id': task_id,
        'job_status': job['status'] if job else status,
        'message': 'Task submitted successfully',
    })


@computing_bp.route('/task/<task_id>', methods=['GET'])
def get_task_status(task_id):
    """Query task status"""
    task = _public(job_store().get(task_id))

    if not task:
        return jsonify({
            'status': 'error',
            'message': 'Task not found'
        }), 404

    return jsonify({
        'status': 'success',
        'task': task,
    })


@computing_bp.route('/task/<task_id>/cancel', methods=['POST'])
def cancel_task(task_id):
    """Cancel a job that has not been claimed yet."""
    repo = job_store()
    if not repo.get(task_id):
        return jsonify({'status': 'error', 'message': 'Task not found'}), 404
    cancelled = repo.cancel(task_id)
    return jsonify({
        'status': 'success' if cancelled else 'error',
        'task_id': task_id,
        'cancelled': cancelled,
        'message': ('Task cancelled' if cancelled
                    else 'Task is not queued any more, running jobs are stopped by their worker'),
    })


@computing_bp.route('/task/<task_id>/retry', methods=['POST'])
def retry_task(task_id):
    """Put a finished job back into the queue."""
    repo = job_store()
    job = repo.get(task_id)
    if not job:
        return jsonify({'status': 'error', 'message': 'Task not found'}), 404
    retried = repo.retry(task_id)
    if retried:
        get_notifier().notify(task_id, job['sector'])
    return jsonify({
        'status': 'success' if retried else 'error',
        'task_id': task_id,
        'retried': retried,
        'message': ('Task requeued' if retried
                    else 'Task is still active, only finished jobs can be retried'),
    })


@computing_bp.route('/task/<task_id>/log', methods=['GET'])
def get_task_log(task_id):
    """Log tail of a job, read on the server side instead of exposing its path."""
    job = job_store().get(task_id)
    if not job:
        return jsonify({'status': 'error', 'message': 'Task not found'}), 404
    tail = sectors.tail_log(job.get('log_path') or '',
                           lines=_as_int(request.args.get('lines'), 50, 1, 500))
    return jsonify({
        'status': 'success',
        'task_id': task_id,
        'job_status': job['status'],
        'log': tail or job.get('tail_log') or '',
    })


@computing_bp.route('/queue/stats', methods=['GET'])
def get_queue_stats():
    """Queue depth by status, plus how many jobs are waiting on a dead owner."""
    repo = job_store()
    stats = repo.stats()
    return jsonify({
        'status': 'success',
        'counts': stats,
        'claimable': repo.count_claimable(),
        'queued': stats.get(QUEUED, 0),
        'running': stats.get(RUNNING, 0),
        'completed': stats.get(COMPLETED, 0),
        'failed': stats.get(FAILED, 0),
        'workers': len(WorkerRepository().list(live_within=120)),
    })
