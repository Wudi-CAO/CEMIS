#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import time
import json
import uuid

from typing import Dict, Any, List, Optional, Union
import requests
import pandas as pd

import config

pending_transactions = []

# Sector names supported by the CaaS calculation service
SECTORS = [
    'power', 'heating', 'aviation', 'industrial_energy', 'industrial_process',
    'buildings', 'agriculture', 'roads', 'grid',
]

# Job states a calculation report can end in, mirrored from the server side queue
TERMINAL_JOB_STATUSES = ('completed', 'failed', 'cancelled')

# -----------------------------------------------------------------------------
class CloudAPIError(Exception):
    """An API answer that is not HTTP 200, keeping the status code and body.

    A plain exception loses the difference between "this dataset does not exist"
    and "the service is broken", which is exactly the difference a caller needs to
    decide whether to retry or to give up.
    """

    def __init__(self, message: str, status_code: int = None, payload: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload

    def is_not_found(self) -> bool:
        return self.status_code == 404


# -----------------------------------------------------------------------------
class CloudClient:
    def __init__(self, remote_host: str = "", app_id: str = "", app_secret: str = ""):
        self.remote_host = remote_host
        self.app_id = app_id
        self.app_secret = app_secret
        self.access_token = None

    def authentication(self, app_id: str = "", app_secret: str = ""):
        self.app_id = app_id or self.app_id
        self.app_secret = app_secret or self.app_secret

        # 模拟获取访问令牌的过程
        self.access_token = "mock_access_token"

    def _get_url(self, path: str) -> str:
        return f"{self.remote_host.rstrip('/')}/{path.lstrip('/')}"

    def _get_headers(self) -> Dict[str, str]:
        """
        Generate HTTP headers for requests

        Returns:
            Dict[str, str]: Dictionary of HTTP headers
        """
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"

        return headers

    def _request(self, method: str, path: str,
                 params: Optional[Dict[str, Any]] = None,
                 data: Optional[Dict[str, Any]] = None,
                 timeout: int = 30) -> Dict[str, Any]:
        """
        Send a request of any verb and return its JSON body

        Args:
            method (str): HTTP method
            path (str): API endpoint path
            params (Optional[Dict[str, Any]]): Query parameters
            data (Optional[Dict[str, Any]]): JSON payload
            timeout (int): Request timeout in seconds

        Returns:
            Dict[str, Any]: Response data as dictionary

        Raises:
            CloudAPIError: If the response status is not 200 or is not JSON
        """
        url = self._get_url(path)
        try:
            response = requests.request(method, url, headers=self._get_headers(),
                                        params=params, json=data, timeout=timeout)
        except Exception as e:
            raise CloudAPIError(f"Error sending {method} request to {path}: {e}")

        try:
            payload = response.json()
        except ValueError:
            payload = None

        if response.status_code != 200:
            detail = (payload or {}).get('error') if isinstance(payload, dict) else None
            message = detail or (response.text[:500] if response.text else 'no response body')
            raise CloudAPIError(f"{method} request to {path} failed: "
                                f"{response.status_code} - {message}",
                                status_code=response.status_code, payload=payload)

        if payload is None:
            raise CloudAPIError(f"{method} request to {path} returned non-JSON content",
                                status_code=response.status_code, payload=response.text[:500])
        return payload

    def get(self, path: str, params: Optional[Dict[str, Any]] = None, timeout: int = 30) -> Dict[str, Any]:
        """
        Send GET request to the specified path

        Args:
            path (str): API endpoint path
            params (Optional[Dict[str, Any]]): Query parameters
            timeout (int): Request timeout in seconds

        Returns:
            Dict[str, Any]: Response data as dictionary

        Raises:
            CloudAPIError: If the request fails
        """
        return self._request('GET', path, params=params, timeout=timeout)

    def post(self, path: str, data: Optional[Dict[str, Any]] = None, timeout: int = 30) -> Dict[str, Any]:
        """
        Send POST request to the specified path

        Args:
            path (str): API endpoint path
            data (Optional[Dict[str, Any]]): JSON payload
            timeout (int): Request timeout in seconds

        Returns:
            Dict[str, Any]: Response data as dictionary

        Raises:
            CloudAPIError: If the request fails
        """
        return self._request('POST', path, data=data, timeout=timeout)

    def put(self, path: str, data: Optional[Dict[str, Any]] = None, timeout: int = 30) -> Dict[str, Any]:
        """
        Send PUT request to the specified path

        Args:
            path (str): API endpoint path
            data (Optional[Dict[str, Any]]): JSON payload
            timeout (int): Request timeout in seconds

        Returns:
            Dict[str, Any]: Response data as dictionary

        Raises:
            CloudAPIError: If the request fails
        """
        return self._request('PUT', path, data=data, timeout=timeout)

    def delete(self, path: str, params: Optional[Dict[str, Any]] = None,
               timeout: int = 30) -> Dict[str, Any]:
        """
        Send DELETE request to the specified path

        Args:
            path (str): API endpoint path
            params (Optional[Dict[str, Any]]): Query parameters
            timeout (int): Request timeout in seconds

        Returns:
            Dict[str, Any]: Response data as dictionary

        Raises:
            CloudAPIError: If the request fails
        """
        return self._request('DELETE', path, params=params, timeout=timeout)


cloud = CloudClient(
    remote_host=config.DATACENTER_REMOTE_HOST,
)
cloud.authentication(
    app_id=config.DATACENTER_APP_ID,
    app_secret=config.DATACENTER_APP_SECRET,
)

computing_cloud = CloudClient(
    remote_host=getattr(config, 'COMPUTING_REMOTE_HOST', '') or config.DATACENTER_REMOTE_HOST,
)
computing_cloud.authentication(
    app_id=config.DATACENTER_APP_ID,
    app_secret=config.DATACENTER_APP_SECRET,
)

chain_cloud = CloudClient(
    remote_host=getattr(config, 'CHAINCODE_REMOTE_HOST', '') or config.DATACENTER_REMOTE_HOST,
)
chain_cloud.authentication(
    app_id=config.DATACENTER_APP_ID,
    app_secret=config.DATACENTER_APP_SECRET,
)

# -----------------------------------------------------------------------------
class DaaS:
    class Dataset:
        def __init__(self):
            pass

        def list_datasets_page(self, sector: str = None, fmt: str = None, q: str = None,
                               limit: int = None, offset: int = 0) -> Dict[str, Any]:
            """
            One catalog page together with the total number of matches

            Args:
                sector (str, optional): Sector filter (e.g. 'power', 'roads')
                fmt (str, optional): Format filter (e.g. 'csv', 'gpkg', 'tif')
                q (str, optional): Substring of the dataset name
                limit (int, optional): Maximum number of entries on this page
                offset (int): Entries to skip

            Returns:
                Dict[str, Any]: Full API response (datasets, count, total, filters)
            """
            params = {}
            if sector:
                params['sector'] = sector
            if fmt:
                params['format'] = fmt
            if q:
                params['q'] = q
            if limit:
                params['limit'] = limit
            if offset:
                params['offset'] = offset
            return cloud.get("/api/datacenter/datasets", params or None)

        def list_datasets(self, sector: str = None, fmt: str = None, q: str = None,
                         limit: int = None, offset: int = 0) -> List[Dict[str, Any]]:
            """
            List registered datasets, optionally filtered

            Args:
                sector (str, optional): Sector filter (e.g. 'power', 'roads')
                fmt (str, optional): Format filter (e.g. 'csv', 'gpkg', 'tif')
                q (str, optional): Substring of the dataset name
                limit (int, optional): Maximum number of entries
                offset (int): Entries to skip

            Returns:
                List[Dict[str, Any]]: Dataset metadata entries
            """
            resp = self.list_datasets_page(sector=sector, fmt=fmt, q=q,
                                           limit=limit, offset=offset)
            return resp.get('datasets', [])

        def iter_datasets(self, sector: str = None, page: int = 100) -> List[Dict[str, Any]]:
            """
            Walk the whole catalog, paging until the reported total is reached

            A truncated listing looks like an empty sector, so a caller that wants
            every entry should page instead of trusting one response.

            Args:
                sector (str, optional): Sector filter
                page (int): Entries fetched per request

            Returns:
                List[Dict[str, Any]]: Every matching dataset metadata entry
            """
            items = []
            offset = 0
            while True:
                resp = self.list_datasets_page(sector=sector, limit=page, offset=offset)
                batch = resp.get('datasets', [])
                items.extend(batch)
                offset += len(batch)
                total = resp.get('total')
                if not batch or (total is not None and offset >= total):
                    return items

        def stats(self) -> Dict[str, Any]:
            """
            Catalog shape: dataset total, per sector and per format counts

            Returns:
                Dict[str, Any]: API response (total, sectors, formats)
            """
            return cloud.get("/api/datacenter/datasets/stats")

        def seed(self) -> Dict[str, Any]:
            """
            Register the shipped catalog entries that storage does not know yet

            Returns:
                Dict[str, Any]: API response (seeded, total)
            """
            return cloud.post("/api/datacenter/datasets/seed", {})

        def get_dataset(self, name: str) -> Dict[str, Any]:
            """
            Get metadata of a single dataset

            Args:
                name (str): Dataset name

            Returns:
                Dict[str, Any]: Dataset metadata
            """
            resp = cloud.get(f"/api/datacenter/datasets/{name}")
            return resp.get('dataset', resp)

        def load_records(self, name: str, limit: int = None) -> Any:
            """
            Load records of a dataset (csv/gpkg/json/tif supported server-side)

            Args:
                name (str): Dataset name
                limit (int, optional): Maximum number of records

            Returns:
                Any: Dataset contents
            """
            params = {'limit': limit} if limit else None
            resp = cloud.get(f"/api/datacenter/datasets/{name}/records", params)
            return resp.get('data', resp)

        def preview(self, name: str, rows: int = 10) -> Dict[str, Any]:
            """
            Preview a dataset: column names plus its first rows

            Args:
                name (str): Dataset name
                rows (int): Maximum number of rows to read

            Returns:
                Dict[str, Any]: API response (kind, columns, rows or preview)
            """
            return cloud.get(f"/api/datacenter/datasets/{name}/preview", {'rows': rows})

        def register_dataset(self, name: str, path_or_table: str,
                             description: str = '', data_type: str = 'file',
                             metadata: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
            """
            Register a new dataset in the data center catalog

            Args:
                name (str): Dataset name
                path_or_table (str): Data path (relative to repository root) or table name
                description (str): Human readable description
                data_type (str): 'file' or 'database'
                metadata (Optional[Dict[str, Any]]): Extra metadata (sector, format...)

            Returns:
                Dict[str, Any]: API response
            """
            payload = {
                'name': name,
                'path_or_table': path_or_table,
                'description': description,
                'data_type': data_type,
                'metadata': metadata or {},
            }
            return cloud.post("/api/datacenter/datasets", payload)

        def update_dataset(self, name: str, description: str = None,
                           data_type: str = None, path_or_table: str = None,
                           metadata: Optional[Dict[str, Any]] = None,
                           merge_metadata: bool = True) -> Dict[str, Any]:
            """
            Change the metadata of one registered dataset

            Omitted arguments keep their stored value, so a partial edit cannot
            blank out catalog details.

            Args:
                name (str): Dataset name
                description (str, optional): New description
                data_type (str, optional): 'file' or 'database'
                path_or_table (str, optional): New data path or table name
                metadata (Optional[Dict[str, Any]]): Metadata to merge or to replace
                merge_metadata (bool): Merge with the stored metadata (default)

            Returns:
                Dict[str, Any]: API response
            """
            payload = {'merge_metadata': bool(merge_metadata)}
            if description is not None:
                payload['description'] = description
            if data_type is not None:
                payload['data_type'] = data_type
            if path_or_table is not None:
                payload['path_or_table'] = path_or_table
            if metadata is not None:
                payload['metadata'] = metadata
            return cloud.put(f"/api/datacenter/datasets/{name}", payload)

        def delete_dataset(self, name: str) -> Dict[str, Any]:
            """
            Remove a dataset from the catalog

            Only the registration is removed; the data file stays where it is.

            Args:
                name (str): Dataset name

            Returns:
                Dict[str, Any]: API response
            """
            return cloud.delete(f"/api/datacenter/datasets/{name}")

        class City:
            def __init__(self):
                self.vehicle = VehicleData()
                self.traffic = TrafficData()
                self.met = MeteorologicalData()
                self.sector_data: Dict[str, "SectorData"] = {}

            def load_data(self, city_name: str, year: int = None,
                          sectors: Optional[List[str]] = None) -> "DaaS.Dataset.City":
                """
                Load city base data (vehicles, traffic, meteorological) and,
                optionally, sector datasets registered in the data center.

                Args:
                    city_name (str): Name of the city
                    year (int, optional): Year of data to retrieve
                    sectors (Optional[List[str]]): Sector names to load

                Returns:
                    DaaS.Dataset.City: self, for chained usage
                """
                self.city_name = city_name
                self.year = year
                self.vehicle.load(city_name, year)
                self.traffic.load(city_name, year)
                self.met.load(city_name, year)

                for sector in (sectors or []):
                    data = SectorData(sector)
                    data.load()
                    self.sector_data[sector] = data

                return self

    class Chain:
        class contract:
            @staticmethod
            def pullTransaction(transaction_type: str, data: list, tx_id: str = None,
                                idempotency_key: str = None,
                                persist: bool = False) -> str:
                """
                Queue a blockchain transaction

                Args:
                    transaction_type (str): Type of transaction
                    data (list): Transaction data
                    tx_id (str, optional): Caller chosen transaction ID
                    idempotency_key (str, optional): Deduplication guard, only used
                        when the transaction is written to the shared ledger
                    persist (bool): Record the pending transaction in the ledger
                        instead of the process local queue, so other processes and
                        a restart can still commit it

                Returns:
                    str: Transaction ID
                """
                if persist:
                    record = DaaS.Chain.contract.createTransaction(
                        transaction_type, data, tx_id=tx_id,
                        idempotency_key=idempotency_key)
                    return record.get('tx_id') or tx_id

                tx_id = tx_id or str(uuid.uuid4())
                pending_transactions.append({
                    'tx_id': tx_id,
                    'transaction_type': transaction_type,
                    'data': _json_safe(data),
                })
                print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Blockchain Transaction Queued - {transaction_type}: {json.dumps({'tx_id': tx_id, 'data': _json_safe(data)}, indent=2, ensure_ascii=False, default=str)}")
                return tx_id

            @staticmethod
            def createTransaction(transaction_type: str, data: Any, tx_id: str = None,
                                  source: str = 'api',
                                  idempotency_key: str = None) -> Dict[str, Any]:
                """
                Record a pending transaction in the shared ledger

                Args:
                    transaction_type (str): Type of transaction
                    data (Any): Transaction payload
                    tx_id (str, optional): Caller chosen transaction ID
                    source (str): Origin recorded with the transaction
                    idempotency_key (str, optional): Resubmitting the same key does
                        not create a second transaction

                Returns:
                    Dict[str, Any]: API response (tx_id, transaction, message)
                """
                payload = {
                    'transaction_type': transaction_type,
                    'data': _json_safe(data),
                    'source': source,
                }
                if tx_id:
                    payload['tx_id'] = tx_id
                if idempotency_key:
                    payload['idempotency_key'] = idempotency_key
                return chain_cloud.post("/api/chaincode/transaction", payload)

            @staticmethod
            def submitTransaction(tx_id: str) -> Dict[str, Any]:
                """
                Commit one ledger recorded transaction by ID

                Args:
                    tx_id (str): Transaction ID

                Returns:
                    Dict[str, Any]: API response (tx_id, block_index, message)
                """
                return chain_cloud.post("/api/chaincode/transaction/submit", {'tx_id': tx_id})

            @staticmethod
            def submitTransactions(tx_ids: List[str]) -> Dict[str, Any]:
                """
                Commit several ledger recorded transactions as one block

                Args:
                    tx_ids (List[str]): Transaction IDs, already known to the ledger

                Returns:
                    Dict[str, Any]: API response (committed_transactions, block_index)
                """
                tx_ids = [tx_id for tx_id in (tx_ids or []) if tx_id]
                if not tx_ids:
                    return {'status': 'success', 'committed_transactions': [],
                            'message': 'No transactions to commit'}
                return chain_cloud.post("/api/chaincode/transaction/submit",
                                       {'transactions': [{'tx_id': tx_id} for tx_id in tx_ids]})

            @staticmethod
            def listPending() -> List[Dict[str, Any]]:
                """
                List transactions waiting for a block in the shared ledger

                Returns:
                    List[Dict[str, Any]]: Pending transaction records
                """
                try:
                    resp = chain_cloud.get("/api/chaincode/transaction/pending")
                    return resp.get('pending_transactions', [])
                except Exception as e:
                    print(f"Failed to list pending transactions: {e}")
                    return []

            @staticmethod
            def commitTransaction(trans_id: str = None,
                                  strict: bool = False) -> Optional[Dict[str, Any]]:
                """
                Commit queued blockchain transaction(s) to the chain

                An identifier the process local queue does not know is committed
                from the ledger instead, so a transaction created by another process
                or by ``pullTransaction(persist=True)`` still resolves.

                Args:
                    trans_id (str, optional): Specific transaction ID to commit.
                                            If None, commits all pending transactions.
                    strict (bool): Re-raise transport errors instead of only printing

                Returns:
                    Optional[Dict[str, Any]]: API response, None when nothing was committed
                """
                try:
                    if trans_id:
                        for transaction in pending_transactions:
                            if transaction['tx_id'] == trans_id:
                                response = chain_cloud.post("/api/chaincode/submitTransaction", {'transactions': [transaction]})
                                print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Blockchain Transaction Committed - {transaction['transaction_type']}")
                                pending_transactions.remove(transaction)
                                return response
                        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Transaction {trans_id} is not queued locally, committing it from the ledger")
                        return DaaS.Chain.contract.submitTransaction(trans_id)

                    if pending_transactions:
                        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Committing {len(pending_transactions)} transactions to blockchain:")
                        response = chain_cloud.post("/api/chaincode/submitTransaction", {'transactions': pending_transactions})
                        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] API Response: {response}")
                        pending_transactions.clear()
                        return response

                    pending = DaaS.Chain.contract.listPending()
                    if pending:
                        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Committing {len(pending)} ledger pending transactions:")
                        response = DaaS.Chain.contract.submitTransactions(
                            [tx.get('tx_id') for tx in pending])
                        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] API Response: {response}")
                        return response

                    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] No pending transactions to commit")
                    return None
                except Exception as e:
                    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Failed to commit transactions to blockchain: {e}")
                    if strict:
                        raise
                    return None

            @staticmethod
            def queryTransaction(trans_id: str) -> Optional[Dict[str, Any]]:
                """
                Query a transaction by ID, pending or committed

                Args:
                    trans_id (str): Transaction ID

                Returns:
                    Optional[Dict[str, Any]]: Transaction record or None
                """
                try:
                    resp = chain_cloud.get(f"/api/chaincode/transaction/{trans_id}")
                    return resp.get('transaction')
                except CloudAPIError as e:
                    if not e.is_not_found():
                        print(f"Failed to query transaction {trans_id}: {e}")
                    return None
                except Exception as e:
                    print(f"Failed to query transaction {trans_id}: {e}")
                    return None

            @staticmethod
            def listTransactions(transaction_type: str = None, status: str = None,
                                 limit: int = None, offset: int = 0) -> List[Dict[str, Any]]:
                """
                List transactions, in log order

                Args:
                    transaction_type (str, optional): Filter by transaction type
                    status (str, optional): 'pending' or 'committed'
                    limit (int, optional): Maximum number of records
                    offset (int): Records to skip

                Returns:
                    List[Dict[str, Any]]: Transaction records
                """
                params = {}
                if transaction_type:
                    params['type'] = transaction_type
                if status:
                    params['status'] = status
                if limit:
                    params['limit'] = limit
                if offset:
                    params['offset'] = offset
                try:
                    resp = chain_cloud.get("/api/chaincode/transactions", params or None)
                    return resp.get('transactions', [])
                except Exception as e:
                    print(f"Failed to list transactions: {e}")
                    return []

            @staticmethod
            def listBlocks(limit: int = 20) -> List[Dict[str, Any]]:
                """
                List mock blocks, newest commit last

                Args:
                    limit (int): Maximum number of blocks

                Returns:
                    List[Dict[str, Any]]: Block records (block_index, transactions...)
                """
                try:
                    resp = chain_cloud.get("/api/chaincode/blocks", {'limit': limit})
                    return resp.get('blocks', [])
                except Exception as e:
                    print(f"Failed to list blocks: {e}")
                    return []

            @staticmethod
            def chainInfo() -> Dict[str, Any]:
                """
                Ledger shape: chain height plus pending and committed totals

                Returns:
                    Dict[str, Any]: API response (height, committed, pending, total)
                """
                return chain_cloud.get("/api/chaincode/blocks", {'limit': 1})

# -----------------------------------------------------------------------------
def _json_safe(value: Any) -> Any:
    """Best-effort conversion of arbitrary objects to JSON-serializable data."""
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, pd.DataFrame):
        return value.to_dict('records')
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    if hasattr(value, '__dict__'):
        return _json_safe(vars(value))
    return str(value)

# -----------------------------------------------------------------------------
class VehicleData:
    def __init__(self):
        """
        Initialize VehicleData instance to store various vehicle-related datasets
        """
        self.vpop = {}
        self.age = {}
        self.vmt = {}
        self.road = {}
        self.fuel = {}
        self.types = [11, 21, 32, 41, 42, 52, 62]

    def load(self, city_name: str, year: int = None):
        """
        Load vehicle data for a specific city and year

        Args:
            city_name (str): Name of the city
            year (int, optional): Year of data to retrieve

        Returns:
            None

        Raises:
            Exception: If data loading fails
        """
        try:
            params = {}
            if city_name:
                params['city'] = city_name
            if year:
                params['year'] = year

            self.vpop = _unwrap(cloud.get("/api/datacenter/vehicles/population", params))
            self.age = _unwrap(cloud.get("/api/datacenter/vehicles/age_distribution", params))
            self.vmt = _unwrap(cloud.get("/api/datacenter/vehicles/vmt", params))
            self.fuel = _unwrap(cloud.get("/api/datacenter/vehicles/fuel_types", params))
            self.road = {'roads': ['road1', 'road2']}

        except Exception as e:
            print(f"Failed to load vehicle data: {e}")
            raise e

# -----------------------------------------------------------------------------
class TrafficData:
    def __init__(self):
        """
        Initialize TrafficData instance to store traffic-related datasets
        """
        self.speed = {}
        self.flow = {}
        self.roads = ['road1', 'road2']

    def load(self, city_name: str, year: int = None):
        """
        Load traffic data for a specific city and year

        Args:
            city_name (str): Name of the city
            year (int, optional): Year of data to retrieve

        Returns:
            None

        Raises:
            Exception: If data loading fails
        """
        try:
            params = {}
            if city_name:
                params['city'] = city_name
            if year:
                params['year'] = year

            self.speed = _unwrap(cloud.get("/api/datacenter/traffic/speed", params))
            self.flow = _unwrap(cloud.get("/api/datacenter/traffic/flow", params))

        except Exception as e:
            print(f"Failed to load traffic data: {e}")
            raise e

# -----------------------------------------------------------------------------
class MeteorologicalData:
    def __init__(self):
        """
        Initialize MeteorologicalData instance to store weather-related datasets
        """
        self.temperature = []
        self.humidity = []
        self.pressure = []
        self.wind_speed = []

    def load(self, city_name: str, year: int = None):
        """
        Load meteorological data for a specific city and year

        Args:
            city_name (str): Name of the city
            year (int, optional): Year of data to retrieve

        Returns:
            None

        Raises:
            Exception: If data loading fails
        """
        try:
            params = {}
            if city_name:
                params['city'] = city_name
            if year:
                params['year'] = year

            city_data = cloud.get("/api/datacenter/met", params)
            if 'met' in city_data:
                self.temperature = city_data['met'].get('temperature') or []
                self.humidity = city_data['met'].get('humidity') or []
                self.pressure = city_data['met'].get('pressure') or []
                self.wind_speed = city_data['met'].get('wind_speed') or []
        except Exception as e:
            print(f"Failed to load meteorological data: {e}")
            raise e

# -----------------------------------------------------------------------------
class SectorData:
    """Activity data for one emission sector, loaded from the DaaS catalog."""

    def __init__(self, sector: str):
        self.sector = sector
        self.datasets: Dict[str, Any] = {}

    def load(self, limit: int = 500):
        """
        Load all datasets registered for this sector

        Args:
            limit (int): Maximum records per dataset
        """
        params = {'sector': self.sector}
        listing = cloud.get("/api/datacenter/datasets", params)
        for item in listing.get('datasets', []):
            name = item['name']
            try:
                resp = cloud.get(f"/api/datacenter/datasets/{name}/records", {'limit': limit})
                self.datasets[name] = resp.get('data', resp)
            except Exception as e:
                print(f"Failed to load dataset {name}: {e}")
        return self.datasets

# -----------------------------------------------------------------------------
def _unwrap(resp: Dict[str, Any]) -> Any:
    """Extract the payload from the standard dataset response envelope."""
    if isinstance(resp, dict) and 'data' in resp:
        return resp['data']
    return resp

# -----------------------------------------------------------------------------
class CaaS:
    def __init__(self):
        pass

    class Calc:
        """Generic sector calculation client (CaaS job API)."""

        def __init__(self):
            pass

        def sectors(self) -> Dict[str, Any]:
            """
            List supported sector calculations with default parameters

            Returns:
                Dict[str, Any]: sector name -> module/args/outputs description
            """
            resp = computing_cloud.get("/api/computing/calc/sectors")
            return resp.get('sectors', {})

        def run(self, sector: str, params: Optional[Dict[str, Any]] = None,
                timeout: int = 60, task_id: str = None, priority: int = None,
                max_attempts: int = None) -> str:
            """
            Submit a sector emission calculation job

            Args:
                sector (str): Sector name (power, heating, aviation, ...)
                params (Optional[Dict[str, Any]]): Overrides of default CLI arguments
                timeout (int): Request timeout in seconds
                task_id (str, optional): Caller chosen job ID, which makes a resubmit
                    of the same calculation reuse the existing job
                priority (int, optional): Queue priority, lower is claimed first
                max_attempts (int, optional): Times the job may be retried after a
                    worker dies

            Returns:
                str: Task ID
            """
            payload = {'sector': sector, 'params': params or {}}
            if task_id:
                payload['id'] = task_id
            if priority is not None:
                payload['priority'] = priority
            if max_attempts is not None:
                payload['max_attempts'] = max_attempts
            resp = computing_cloud.post(f"/api/computing/calc/{sector}", payload, timeout=timeout)
            task_id = resp.get('task_id')
            if not task_id:
                raise Exception(f"Failed to submit {sector} calculation: {resp}")
            return task_id

        def status(self, task_id: str) -> Dict[str, Any]:
            """
            Query job status

            Args:
                task_id (str): Task ID returned by run()

            Returns:
                Dict[str, Any]: Task record (status, exit_code, tail_log...)
            """
            resp = computing_cloud.get(f"/api/computing/task/{task_id}")
            return resp.get('task', resp)

        def wait(self, task_id: str, timeout: int = 1800, poll: int = 3) -> Dict[str, Any]:
            """
            Poll a job until it reaches a final state or the timeout expires

            Args:
                task_id (str): Task ID returned by run()
                timeout (int): Maximum wait time in seconds
                poll (int): Poll interval in seconds

            Returns:
                Dict[str, Any]: Final task record

            Raises:
                TimeoutError: If the job does not finish in time
            """
            deadline = time.time() + timeout
            while time.time() < deadline:
                task = self.status(task_id)
                if task.get('status') in TERMINAL_JOB_STATUSES:
                    return task
                time.sleep(poll)
            raise TimeoutError(f"Task {task_id} did not finish within {timeout}s")

        def list_jobs(self, status: str = None, sector: str = None,
                      limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
            """
            Recent jobs, filterable by status and sector

            Args:
                status (str, optional): 'queued', 'running', 'completed', 'failed'...
                sector (str, optional): Sector name
                limit (int): Maximum number of jobs
                offset (int): Jobs to skip

            Returns:
                List[Dict[str, Any]]: Job records
            """
            return self.list_jobs_page(status=status, sector=sector,
                                       limit=limit, offset=offset).get('jobs', [])

        def list_jobs_page(self, status: str = None, sector: str = None,
                           limit: int = 50, offset: int = 0) -> Dict[str, Any]:
            """
            One page of jobs plus the queue counters

            Args:
                status (str, optional): Job status filter
                sector (str, optional): Sector filter
                limit (int): Maximum number of jobs
                offset (int): Jobs to skip

            Returns:
                Dict[str, Any]: API response (jobs, counts, limit, offset)
            """
            params = {'limit': limit, 'offset': offset}
            if status:
                params['status'] = status
            if sector:
                params['sector'] = sector
            return computing_cloud.get("/api/computing/calc/jobs", params)

        def list_workers(self, live_within: int = 120) -> List[Dict[str, Any]]:
            """
            Workers that heartbeat recently, with what each of them processed

            Args:
                live_within (int): Seconds a worker may stay silent and still count
                    as live

            Returns:
                List[Dict[str, Any]]: Worker records
            """
            resp = computing_cloud.get("/api/computing/calc/workers",
                                      {'live_within': live_within})
            return resp.get('workers', [])

        def reap(self) -> Dict[str, Any]:
            """
            Return jobs of workers that stopped heartbeating to the queue

            Recovers immediately after a killed worker instead of waiting for its
            lease to expire.

            Returns:
                Dict[str, Any]: API response (requeued, expired...)
            """
            return computing_cloud.post("/api/computing/calc/reap", {})

        def queue_stats(self) -> Dict[str, Any]:
            """
            Queue depth by status, plus live worker count

            Returns:
                Dict[str, Any]: API response (counts, claimable, queued, running...)
            """
            return computing_cloud.get("/api/computing/queue/stats")

        def cancel(self, task_id: str) -> bool:
            """
            Cancel a job that has not been claimed yet

            A running job is not cancelled through this call: its own worker stops
            it, so the return value says whether anything changed.

            Args:
                task_id (str): Task ID returned by run()

            Returns:
                bool: True when the job left the queue
            """
            resp = computing_cloud.post(f"/api/computing/task/{task_id}/cancel", {})
            return bool(resp.get('cancelled'))

        def retry(self, task_id: str) -> bool:
            """
            Put a finished job back into the queue

            Args:
                task_id (str): Task ID returned by run()

            Returns:
                bool: True when the job was requeued
            """
            resp = computing_cloud.post(f"/api/computing/task/{task_id}/retry", {})
            return bool(resp.get('retried'))

        def log(self, task_id: str, lines: int = 50) -> str:
            """
            Tail of a job log, read on the server side

            Args:
                task_id (str): Task ID returned by run()
                lines (int): Maximum number of trailing lines

            Returns:
                str: Log text, empty when the job has written nothing yet
            """
            resp = computing_cloud.get(f"/api/computing/task/{task_id}/log",
                                      {'lines': lines})
            return resp.get('log') or ''

        def report(self, task_id: str, status: str = None, result: Any = None,
                   sector: str = 'task', module: str = 'client report',
                   update: bool = False) -> Dict[str, Any]:
            """
            Report a task from an external worker (legacy generic endpoint)

            Args:
                task_id (str): Task ID, created when unknown
                status (str, optional): Reported execution status
                result (Any, optional): Reported execution result
                sector (str): Sector the task belongs to
                module (str): What produced the report
                update (bool): Use PUT, the spelling the legacy workers send

            Returns:
                Dict[str, Any]: API response
            """
            payload = {'id': task_id, 'sector': sector, 'module': module}
            if status:
                payload['status'] = status
            if result is not None:
                payload['result'] = _json_safe(result)
            if update:
                return computing_cloud.put("/api/computing/task", payload)
            return computing_cloud.post("/api/computing/task", payload)

        def result_paths(self, task_id: str) -> List[str]:
            """
            Get result file paths of a completed job

            Args:
                task_id (str): Task ID returned by run()

            Returns:
                List[str]: Absolute paths of result files
            """
            task = self.status(task_id)
            return task.get('result_paths', [])

    class MOVES:
        def __init__(self):
            """
            Initialize MOVES calculator
            """
            pass

        def calc(self, vpop, age, vmt, road, fuel, speed, met):
            """
            Calculate emission factors using MOVES model

            Args:
                vpop: Vehicle population data
                age: Age distribution data
                vmt: Vehicle miles traveled data
                road: Road type data
                fuel: Fuel type data
                speed: Speed data
                met: Meteorological data

            Returns:
                Dict[str, Any]: Emission factor calculation result
            """
            scenario_id = getattr(config, 'DEFAULT_SCENARIO_ID', 'default_scenario')

            self.set_age_distribution_data(age, scenario_id)
            self.set_road_vmt_data(vmt, scenario_id)

            self._run_moves(scenario_id)

            ef_result = self.get_emission_factors(
                scenario_id, vpop, age, vmt, road, fuel, met, speed
            )

            return ef_result.get('emission_factors', ef_result)

        def set_year(self, year: int) -> bool:
            """
            Set the year for calculations

            Args:
                year (int): Year to set

            Returns:
                bool: True if successful

            Raises:
                RuntimeError: If setting year fails
            """
            try:
                return True
            except Exception as e:
                raise RuntimeError(f"Failed to set year: {str(e)}")

        def set_age_distribution_data(
            self, data: Union[Dict, pd.DataFrame], scenario_id: str
        ) -> Dict[str, Any]:
            """
            Upload age distribution data for MOVES calculation

            Args:
                data (Union[Dict, pd.DataFrame]): Age distribution data
                scenario_id (str): Scenario identifier

            Returns:
                Dict[str, Any]: API response

            Raises:
                Exception: If upload fails
            """
            try:
                payload = {
                    "scenario_id": scenario_id,
                    "data": _json_safe(data),
                }

                return computing_cloud.post("/api/computing/moves/age-distribution", payload)
            except Exception as e:
                raise Exception(f"Failed to upload age distribution data: {str(e)}")

        def set_road_vmt_data(
            self, data: Union[Dict, pd.DataFrame], scenario_id: str
        ) -> Dict[str, Any]:
            """
            Upload road VMT (Vehicle Miles Traveled) data for MOVES calculation

            Args:
                data (Union[Dict, pd.DataFrame]): Road VMT data
                scenario_id (str): Scenario identifier

            Returns:
                Dict[str, Any]: API response

            Raises:
                Exception: If upload fails
            """
            try:
                payload = {
                    "scenario_id": scenario_id,
                    "data": _json_safe(data),
                }

                return computing_cloud.post("/api/computing/moves/road-vmt", payload)
            except Exception as e:
                raise Exception(f"Failed to upload road VMT data: {str(e)}")

        def get_emission_factors(
            self,
            scenario_id: str,
            vpop,
            age,
            vmt,
            road,
            fuel,
            met,
            speed,
            pollutant_types: Optional[list] = None,
        ) -> Dict[str, Any]:
            """
            Retrieve emission factors from MOVES calculation.
            Large input objects are sent in the POST body.

            Args:
                scenario_id (str): Scenario identifier
                vpop: Vehicle population data
                age: Age distribution data
                vmt: Vehicle miles traveled data
                road: Road type data
                fuel: Fuel type data
                met: Meteorological data
                speed: Speed data
                pollutant_types (Optional[list]): List of pollutant types to retrieve

            Returns:
                Dict[str, Any]: Emission factors result

            Raises:
                Exception: If retrieval fails
            """
            try:
                payload = {
                    "scenario_id": scenario_id,
                    "vpop": _json_safe(vpop),
                    "age": _json_safe(age),
                    "vmt": _json_safe(vmt),
                    "road": _json_safe(road),
                    "fuel": _json_safe(fuel),
                    "met": _json_safe(met),
                    "speed": _json_safe(speed),
                }
                if pollutant_types:
                    payload["pollutant_types"] = list(pollutant_types)

                return computing_cloud.post("/api/computing/moves/emission-factors", payload, timeout=60)
            except Exception as e:
                raise Exception(f"Failed to get emission factors: {str(e)}")

        def fetch_emission_factors(self, scenario_id: str) -> Dict[str, Any]:
            """
            Retrieve the emission factor table without resending the input data

            Args:
                scenario_id (str): Scenario identifier

            Returns:
                Dict[str, Any]: API response (scenario_id, emission_factors)

            Raises:
                Exception: If retrieval fails
            """
            try:
                return computing_cloud.get("/api/computing/moves/emission-factors",
                                          {'scenario_id': scenario_id})
            except Exception as e:
                raise Exception(f"Failed to fetch emission factors: {str(e)}")

        def _run_moves(
            self, scenario_id: str, parameters: Optional[Dict[str, Any]] = None
        ) -> Dict[str, Any]:
            """
            Execute MOVES model calculation

            Args:
                scenario_id (str): Scenario identifier
                parameters (Optional[Dict[str, Any]]): Additional parameters for calculation

            Returns:
                Dict[str, Any]: API response

            Raises:
                Exception: If execution fails
            """
            try:
                payload = {"scenario_id": scenario_id, "parameters": parameters or {}}
                return computing_cloud.post("/api/computing/moves/run", payload)
            except Exception as e:
                raise Exception(f"Failed to run MOVES: {str(e)}")
