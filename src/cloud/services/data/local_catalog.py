#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

"""
Local file-based dataset catalog for CEMIS DaaS.

Used as the metadata store when the MySQL datasets table is not configured
or unavailable. The catalog lives in <repo>/data/datasets_catalog.json and
maps dataset names to files under the repository data directory.
"""

import json
import os
from typing import Any, Dict, List, Optional

# Repository root: the directory that hosts data/, output/ and src/
NEW_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..')
)
CATALOG_PATH = os.path.join(NEW_ROOT, 'data', 'datasets_catalog.json')

_FORMAT_BY_EXT = {
    '.csv': 'csv',
    '.xlsx': 'xlsx',
    '.nc': 'nc',
    '.gpkg': 'gpkg',
    '.shp': 'shp',
    '.json': 'json',
    '.tif': 'tif',
    '.tiff': 'tif',
}


def infer_format(path_or_table: str, default: str = 'file') -> str:
    """Guess a dataset format from a file extension.

    Shared by the file catalog and the dataset store so that a registered dataset
    carries the same ``metadata.format`` value whichever of the two it came from:
    the record readers dispatch on it.
    """
    ext = os.path.splitext(path_or_table or '')[1].lower()
    return _FORMAT_BY_EXT.get(ext, default)


class LocalCatalog:
    """File-based dataset metadata store compatible with DatasetManager."""

    def __init__(self, catalog_path: str = CATALOG_PATH):
        self.catalog_path = catalog_path
        self._datasets: Dict[str, Dict[str, Any]] = {}
        self.load()

    def load(self):
        if os.path.exists(self.catalog_path):
            try:
                with open(self.catalog_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                self._datasets = data.get('datasets', {})
            except (json.JSONDecodeError, OSError):
                self._datasets = {}
        else:
            self._datasets = {}

    def save(self):
        os.makedirs(os.path.dirname(self.catalog_path), exist_ok=True)
        with open(self.catalog_path, 'w', encoding='utf-8') as f:
            json.dump({'datasets': self._datasets}, f, indent=2, ensure_ascii=False)
            f.write('\n')

    def get_dataset(self, name: str) -> Optional[Dict[str, Any]]:
        info = self._datasets.get(name)
        if info is None:
            return None
        result = dict(info)
        result['name'] = name
        return result

    def list_datasets(self, sector: Optional[str] = None) -> List[Dict[str, Any]]:
        items = []
        for name, info in self._datasets.items():
            if sector and (info.get('metadata') or {}).get('sector') != sector:
                continue
            item = dict(info)
            item['name'] = name
            items.append(item)
        return items

    def add_dataset(self, name: str, description: str = '', data_type: str = 'file',
                    path_or_table: str = '', metadata: Dict[str, Any] = None) -> bool:
        if name in self._datasets:
            return False
        metadata = dict(metadata or {})
        if not metadata.get('format') and path_or_table:
            metadata['format'] = infer_format(path_or_table)
        self._datasets[name] = {
            'description': description,
            'data_type': data_type,
            'path_or_table': path_or_table,
            'metadata': metadata,
        }
        self.save()
        return True

    def delete_dataset(self, name: str) -> bool:
        if name in self._datasets:
            del self._datasets[name]
            self.save()
            return True
        return False

    @staticmethod
    def resolve_path(path_or_table: str) -> str:
        if os.path.isabs(path_or_table):
            return path_or_table
        return os.path.normpath(os.path.join(NEW_ROOT, path_or_table))


# Global instance for easy access
dataset_catalog = LocalCatalog()


def get_dataset_info(name: str) -> Optional[Dict[str, Any]]:
    """
    Retrieve dataset metadata. Uses MySQL store when configured, otherwise
    (or on failure) falls back to the local file catalog.
    """
    try:
        from config import DB_HOST
    except ImportError:
        DB_HOST = ''

    if DB_HOST:
        try:
            from services.data.dataset import dataset_manager
            info = dataset_manager.get_dataset(name)
            if info:
                return info
        except Exception:
            pass

    return dataset_catalog.get_dataset(name)
