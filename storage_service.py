"""
Azure Blob Storage Service
Handles data access to Azure Storage with caching and error handling
"""

import json
import logging
import time
from typing import Dict, List, Optional
from azure.storage.blob import BlobServiceClient, ContainerClient
from azure.core.exceptions import AzureError, ResourceNotFoundError

logger = logging.getLogger(__name__)


class AzureStorageService:
    """Abstraction layer for Azure Storage operations"""

    def __init__(self, connection_string: str, container_name: str, cache_ttl: int = 3600):
        """
        Initialize Azure Storage Service

        Args:
            connection_string: Azure Storage connection string (with account key or SAS)
            container_name: Name of the blob container
            cache_ttl: Cache time-to-live in seconds (default: 3600 = 1 hour)
        """
        self.connection_string = connection_string
        self.container_name = container_name
        self.cache_ttl = cache_ttl

        # Initialize blob service client
        try:
            self.blob_service_client = BlobServiceClient.from_connection_string(connection_string)
            self.container_client = self.blob_service_client.get_container_client(container_name)
            logger.info(f"Connected to Azure Storage container: {container_name}")
        except Exception as e:
            logger.error(f"Failed to connect to Azure Storage: {str(e)}")
            raise

        # Cache for read-heavy data (entities and relationships)
        self._cache = {}
        self._cache_timestamps = {}

    def _is_cache_valid(self, cache_key: str) -> bool:
        """Check if cached data is still valid"""
        if cache_key not in self._cache_timestamps:
            return False

        elapsed = time.time() - self._cache_timestamps[cache_key]
        return elapsed < self.cache_ttl

    def _get_from_cache(self, cache_key: str) -> Optional[Dict]:
        """Get data from cache if valid"""
        if self._is_cache_valid(cache_key):
            logger.info(f"Cache hit for {cache_key}")
            return self._cache.get(cache_key)
        return None

    def _set_cache(self, cache_key: str, data: Dict):
        """Store data in cache"""
        self._cache[cache_key] = data
        self._cache_timestamps[cache_key] = time.time()
        logger.info(f"Cached {cache_key}")

    def invalidate_cache(self, cache_key: Optional[str] = None):
        """Clear cache for specific key or all caches"""
        if cache_key:
            self._cache.pop(cache_key, None)
            self._cache_timestamps.pop(cache_key, None)
            logger.info(f"Invalidated cache for {cache_key}")
        else:
            self._cache.clear()
            self._cache_timestamps.clear()
            logger.info("Cleared all caches")

    def _download_blob(self, blob_name: str, use_cache: bool = True) -> Dict:
        """
        Download and parse JSON blob from Azure Storage

        Args:
            blob_name: Name of the blob to download
            use_cache: Whether to use caching for this blob

        Returns:
            Parsed JSON data as dictionary
        """
        # Check cache first
        if use_cache:
            cached_data = self._get_from_cache(blob_name)
            if cached_data is not None:
                return cached_data

        # Download from blob storage
        try:
            blob_client = self.container_client.get_blob_client(blob_name)
            logger.info(f"Downloading blob: {blob_name}")

            download_stream = blob_client.download_blob()
            blob_data = download_stream.readall()

            # Parse JSON
            data = json.loads(blob_data.decode('utf-8'))

            # Cache if enabled
            if use_cache:
                self._set_cache(blob_name, data)

            logger.info(f"Successfully downloaded {blob_name} ({len(blob_data)} bytes)")
            return data

        except ResourceNotFoundError:
            logger.error(f"Blob not found: {blob_name}")
            raise
        except AzureError as e:
            logger.error(f"Azure Storage error downloading {blob_name}: {str(e)}")
            raise
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse JSON from {blob_name}: {str(e)}")
            raise

    def _upload_blob(self, blob_name: str, data: Dict):
        """
        Upload JSON data to blob storage

        Args:
            blob_name: Name of the blob to upload
            data: Dictionary data to upload as JSON
        """
        try:
            blob_client = self.container_client.get_blob_client(blob_name)

            # Convert to JSON string
            json_data = json.dumps(data, indent=2)
            blob_data = json_data.encode('utf-8')

            logger.info(f"Uploading blob: {blob_name} ({len(blob_data)} bytes)")

            # Upload (overwrite if exists)
            blob_client.upload_blob(blob_data, overwrite=True)

            logger.info(f"Successfully uploaded {blob_name}")

            # Invalidate cache for this blob
            self.invalidate_cache(blob_name)

        except AzureError as e:
            logger.error(f"Azure Storage error uploading {blob_name}: {str(e)}")
            raise

    # Read-only operations (cached)

    def load_entities_from_blob(self) -> Dict:
        """
        Load entities.json from blob storage with caching

        Returns:
            Dictionary with entities data
        """
        return self._download_blob("entities.json", use_cache=True)

    def load_relationships_from_blob(self) -> Dict:
        """
        Load entity_relationships.json from blob storage with caching

        Returns:
            Dictionary with relationships data
        """
        return self._download_blob("entity_relationships.json", use_cache=True)

    # CRUD operations for audit logs (not cached)

    def load_audit_logs_from_blob(self) -> Dict:
        """
        Load audit_log.json from blob storage (no caching)

        Returns:
            Dictionary with audit logs data
        """
        return self._download_blob("audit_log.json", use_cache=False)

    def save_audit_log_to_blob(self, audit_log: Dict) -> Dict:
        """
        Create new audit log entry

        Args:
            audit_log: New audit log entry to add

        Returns:
            The created audit log entry
        """
        # Load current audit logs
        audit_data = self.load_audit_logs_from_blob()
        audit_logs = audit_data.get("audit_logs", [])

        # Generate new ID
        max_id = max([log.get("AUDIT_LOG_ID", 0) for log in audit_logs], default=0)
        audit_log["AUDIT_LOG_ID"] = max_id + 1

        # Add to list
        audit_logs.append(audit_log)
        audit_data["audit_logs"] = audit_logs

        # Save back to blob
        self._upload_blob("audit_log.json", audit_data)

        logger.info(f"Created audit log entry: {audit_log['AUDIT_LOG_ID']}")
        return audit_log

    def update_audit_log_in_blob(self, audit_log_id: int, updates: Dict) -> Dict:
        """
        Update existing audit log entry

        Args:
            audit_log_id: ID of the audit log to update
            updates: Dictionary of fields to update

        Returns:
            The updated audit log entry
        """
        # Load current audit logs
        audit_data = self.load_audit_logs_from_blob()
        audit_logs = audit_data.get("audit_logs", [])

        # Find and update the log
        log_found = False
        updated_log = None

        for log in audit_logs:
            if log.get("AUDIT_LOG_ID") == audit_log_id:
                log.update(updates)
                updated_log = log
                log_found = True
                break

        if not log_found:
            raise ValueError(f"Audit log with ID {audit_log_id} not found")

        # Save back to blob
        audit_data["audit_logs"] = audit_logs
        self._upload_blob("audit_log.json", audit_data)

        logger.info(f"Updated audit log entry: {audit_log_id}")
        return updated_log

    def delete_audit_log_from_blob(self, audit_log_id: int) -> bool:
        """
        Delete audit log entry

        Args:
            audit_log_id: ID of the audit log to delete

        Returns:
            True if deleted successfully
        """
        # Load current audit logs
        audit_data = self.load_audit_logs_from_blob()
        audit_logs = audit_data.get("audit_logs", [])

        # Filter out the log to delete
        original_count = len(audit_logs)
        audit_logs = [log for log in audit_logs if log.get("AUDIT_LOG_ID") != audit_log_id]

        if len(audit_logs) == original_count:
            raise ValueError(f"Audit log with ID {audit_log_id} not found")

        # Save back to blob
        audit_data["audit_logs"] = audit_logs
        self._upload_blob("audit_log.json", audit_data)

        logger.info(f"Deleted audit log entry: {audit_log_id}")
        return True
