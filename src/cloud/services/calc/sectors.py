#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""Sector calculation registry shared by the CaaS API and the calc workers.

The registry used to live inside webapi/computing.py. It moved here because a
calculation worker must be able to start a sector job without importing Flask or
the HTTP layer, and because the API process and the worker process now have to
agree on the same command line for one job.
"""

import hashlib
import os
import re
import sys

# Repository root: the directory that hosts data/, output/ and src/.
# This file sits four levels below it.
NEW_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                        '..', '..', '..', '..'))

# Module package of the emission calculations, invoked with ``python -m``
EMI_PACKAGE = 'src.cloud.services.calc.emi'

SECTOR_JOBS = {
    'power': {
        'module': 'power_GHG',
        'args': {
            'fuels': 'data/beijing2021_power/fuels.csv',
            'plants': 'data/beijing2021_power/plants.csv',
            'output': 'output/api/power/beijing2021_power.csv',
        },
        'outputs': ['output/api/power/beijing2021_power.csv'],
    },
    'aviation': {
        'module': 'aviation_GHG',
        'args': {
            'fleet': 'data/beijing2021_aviation/fleet.csv',
            'movements': 'data/beijing2021_aviation/movements.csv',
            'output': 'output/api/aviation/beijing2021_aviation.csv',
        },
        'outputs': ['output/api/aviation/beijing2021_aviation.csv'],
    },
    'heating': {
        'module': 'heating_GHG',
        'args': {
            'fuels': 'data/beijing2021_heating/fuels.csv',
            'boilers': 'data/beijing2021_heating/boilers.csv',
            'parcels': 'data/beijing2021_heating/heating_parcels.gpkg',
            'output': 'output/api/heating/beijing2021_heating.csv',
        },
        'outputs': ['output/api/heating/beijing2021_heating.csv'],
    },
    'industrial_energy': {
        'module': 'industrial_energy_GHG',
        'args': {
            'fuels': 'data/beijing2021_industrial_energy/fuels.csv',
            'parcels': 'data/beijing2021_industrial_energy/parcels.csv',
            'enterprises': 'data/beijing2021_industrial_energy/enterprises.csv',
            'output': 'output/api/industrial_energy/beijing2021_industrial_energy.csv',
        },
        'outputs': ['output/api/industrial_energy/beijing2021_industrial_energy.csv'],
    },
    'industrial_process': {
        'module': 'industrial_process_GHG',
        'args': {
            'activities': 'data/beijing2021_industrial_process/activities.csv',
            'sites': 'data/beijing2021_industrial_process/sites.csv',
            'output': 'output/api/industrial_process/beijing2021_industrial_process.csv',
        },
        'outputs': ['output/api/industrial_process/beijing2021_industrial_process.csv'],
    },
    'buildings': {
        'module': 'buildings_GHG_space',
        'args': {
            'fuels': 'data/beijing2021_buildings/fuels.csv',
            'buildings': 'data/beijing2021_buildings/buildings_sample.gpkg',
            'normalization': 'data/beijing2021_buildings/normalization.json',
            'output': 'output/api/buildings/beijing2021_buildings_sample.gpkg',
        },
        'outputs': ['output/api/buildings/beijing2021_buildings_sample.gpkg'],
    },
    'agriculture': {
        'module': 'agriculture_GHG_space',
        'args': {
            'fuels': 'data/beijing2021_agriculture/fuels.csv',
            'land': 'data/beijing2021_agriculture/sample_farmland.gpkg',
            'normalization': 'data/beijing2021_agriculture/normalization.json',
            'output': 'output/api/agriculture/beijing2021_agriculture_sample.gpkg',
        },
        'outputs': ['output/api/agriculture/beijing2021_agriculture_sample.gpkg'],
    },
    'roads': {
        'module': 'roads_GHG',
        'args': {
            'input-dir': 'data/beijing2021_roads',
            'output': 'output/api/roads/beijing2021_roads_sample.gpkg',
        },
        'outputs': ['output/api/roads/beijing2021_roads_sample.gpkg'],
    },
    'grid': {
        'module': 'grid_GHG',
        'args': {
            'template': 'data/beijing2021_grid/city_mask_500m.tif',
            'inputs': 'data/beijing2021_grid/sample_inputs.json',
            'output-dir': 'output/api/grid',
        },
        'outputs': [
            'output/api/grid/total_500m_2021.tif',
            'output/api/grid/grid_audit.json',
        ],
    },
}

#: argument names that hold a destination path rather than an input
_OUTPUT_ARGS = ('output', 'output-dir')

#: Sectors whose calculation module writes into a directory it must create itself
#: and refuses to start when that directory already exists (``grid_GHG`` keeps a
#: result directory immutable, so an overwrite is impossible). Reusing one fixed
#: directory would therefore make every run after the first one fail, which is why
#: each job gets its own run directory below the configured one.
_FRESH_DIR_SECTORS = ('grid',)

#: characters a caller supplied job identifier may not contribute to a path, since
#: it is used for the run directory and the log file name of a calculation
_UNSAFE_NAME_CHARS = re.compile(r'[^A-Za-z0-9._-]+')


def known_sectors():
    """Sector names accepted by the CaaS endpoints."""
    return sorted(SECTOR_JOBS.keys())


def describe_sectors():
    """Sector registry as returned by ``GET /calc/sectors``."""
    return {
        sector: {
            'module': cfg['module'],
            'default_args': dict(cfg['args']),
            'outputs': list(cfg['outputs']),
        }
        for sector, cfg in SECTOR_JOBS.items()
    }


def abs_path(rel_path):
    """Resolve a repository relative path against the project root."""
    return os.path.normpath(os.path.join(NEW_ROOT, str(rel_path)))


def resolve_args(sector, overrides=None):
    """Merge caller overrides into the registry defaults for one sector."""
    cfg = SECTOR_JOBS[sector]
    args = dict(cfg['args'])
    for key, value in (overrides or {}).items():
        args[str(key).lstrip('-')] = str(value)
    return args


def output_arg_key(sector):
    """Registry argument name holding the destination of a sector job."""
    for key in SECTOR_JOBS[sector]['args']:
        if key in _OUTPUT_ARGS:
            return key
    return None


def _run_dir(value, job_id):
    """Per job directory below a ``_FRESH_DIR_SECTORS`` output directory."""
    base = str(value).replace('\\', '/').rstrip('/')
    slug = name_slug(job_id)
    return '%s/%s' % (base, slug) if slug else base


def name_slug(job_id, keep=64):
    """Filesystem safe and per job unique fragment of a job identifier.

    Cutting an identifier down to a fixed prefix looks harmless and is not: ids such
    as ``multi-201108-7`` and ``multi-202210-7`` share their first eight characters,
    so the second job was handed the result directory of the first one and
    ``grid_GHG`` refused to overwrite an existing result. The identifier is
    therefore kept whole, and only shortened when it is too long for a name or
    carries characters a path may not hold - in which case a digest of the original
    is appended so that two different ids cannot be flattened onto one name.
    """
    raw = str(job_id or '')
    if not raw:
        return ''
    name = _UNSAFE_NAME_CHARS.sub('_', raw).strip('._') or 'job'
    if len(name) > keep or name != raw:
        name = '%s-%s' % (name[:keep], hashlib.sha1(raw.encode('utf-8')).hexdigest()[:8])
    return name


def build_command(sector, overrides=None, job_id=None):
    """Return ``(argv, final_args)`` for a sector calculation.

    The argv is persisted with the job row, so the worker executes exactly what
    the API accepted instead of rebuilding it from a possibly changed registry.
    ``job_id`` has to be passed by both callers, otherwise the two would disagree
    on the run directory of a ``_FRESH_DIR_SECTORS`` job.
    """
    args = resolve_args(sector, overrides)
    out_key = output_arg_key(sector)
    if out_key and sector in _FRESH_DIR_SECTORS:
        args[out_key] = _run_dir(args[out_key], job_id)
    cmd = [sys.executable, '-m', '%s.%s' % (EMI_PACKAGE, SECTOR_JOBS[sector]['module'])]
    for name, value in args.items():
        cmd.extend(['--%s' % name, value])
    return cmd, args


def result_paths(sector, args):
    """Absolute paths a finished calculation is expected to have written."""
    key = output_arg_key(sector)
    if key and sector in _FRESH_DIR_SECTORS:
        # The registry declares the files inside the output directory, so they have
        # to follow the run directory instead of being reported as the directory
        # itself: a directory always "exists" and would hide a failed run.
        default = str(SECTOR_JOBS[sector]['args'][key]).replace('\\', '/').rstrip('/')
        fresh = str(args.get(key) or default).replace('\\', '/').rstrip('/')
        outputs = [path.replace(default + '/', fresh + '/') for path in SECTOR_JOBS[sector]['outputs']]
    else:
        outputs = [value for name, value in args.items() if name in _OUTPUT_ARGS]
        if not outputs:
            outputs = SECTOR_JOBS[sector]['outputs']
    return [abs_path(path) if not os.path.isabs(path) else os.path.normpath(path)
            for path in outputs]


def prepare_outputs(args):
    """Create the destination directories a job writes into.

    A fresh run directory is deliberately not created here: the module that owns
    it treats an existing directory as a request to overwrite.
    """
    for key, value in args.items():
        if key in _OUTPUT_ARGS and str(value).startswith(('output/', 'output\\')):
            path = abs_path(value)
            target = path if os.path.isdir(path) else os.path.dirname(path)
            if target:
                os.makedirs(target, exist_ok=True)


def log_path(sector, job_id):
    """Worker side log file of one job (created lazily by the worker)."""
    directory = abs_path(os.path.join('output', 'api', 'logs'))
    return os.path.join(directory, '%s_%s.log' % (sector, name_slug(job_id) or 'default'))


def tail_log(log_path, lines=20):
    """Last ``lines`` lines of a job log, empty when unavailable."""
    if not log_path:
        return ''
    try:
        with open(log_path, 'r', encoding='utf-8', errors='replace') as handle:
            return ''.join(handle.readlines()[-lines:])
    except OSError:
        return ''


def child_env():
    """Environment for a calculation child process.

    The calculation modules import both as ``src.cloud.*`` (from NEW_ROOT) and as
    cloud local packages, so the cloud directory stays on PYTHONPATH for workers
    started from an arbitrary current directory.
    """
    env = dict(os.environ)
    cloud_dir = os.path.join(NEW_ROOT, 'src', 'cloud')
    existing = env.get('PYTHONPATH', '')
    env['PYTHONPATH'] = (existing + os.pathsep + cloud_dir) if existing else cloud_dir
    return env
