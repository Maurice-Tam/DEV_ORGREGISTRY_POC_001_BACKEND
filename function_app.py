import azure.functions as func
import datetime
import json
import logging
import os
from pathlib import Path
from typing import Optional

app = func.FunctionApp()

# Initialize storage service (Azure Blob Storage or local files)
storage_service = None
use_azure_storage = False

# Try to initialize Azure Storage if connection string is provided
connection_string = os.getenv("AZURE_STORAGE_CONNECTION_STRING")
container_name = os.getenv("AZURE_STORAGE_CONTAINER_NAME", "data")
cache_ttl = int(os.getenv("AZURE_STORAGE_CACHE_TTL", "3600"))

if connection_string:
    try:
        from storage_service import AzureStorageService
        storage_service = AzureStorageService(
            connection_string=connection_string,
            container_name=container_name,
            cache_ttl=cache_ttl
        )
        use_azure_storage = True
        logging.info(f"✅ Using Azure Blob Storage (container: {container_name})")
    except Exception as e:
        logging.error(f"❌ Failed to initialize Azure Storage: {str(e)}")
        logging.info("Falling back to local files...")
        use_azure_storage = False

# Load data from Azure Storage or local files
if use_azure_storage and storage_service:
    # Load from Azure Blob Storage
    logging.info("Loading data from Azure Blob Storage...")
    data = storage_service.load_entities_from_blob()
    relationships_data = storage_service.load_relationships_from_blob()
else:
    # Fallback to local files
    logging.info("Loading data from local files...")
    entities_file = Path(__file__).parent / "data" / "entities.json"
    with open(entities_file, 'r') as f:
        data = json.load(f)

    relationships_file = Path(__file__).parent / "data" / "entity_relationships.json"
    with open(relationships_file, 'r') as f:
        relationships_data = json.load(f)

# Create indexes for faster lookups
entities_list = data.get("entities", [])
entities_by_id = {e["organization_id"]: e for e in entities_list}
entities_by_type = {}

for entity in entities_list:
    entity_type = entity.get("entity_type")
    if entity_type not in entities_by_type:
        entities_by_type[entity_type] = []
    entities_by_type[entity_type].append(entity)

# Create indexes for relationships
relationships_list = relationships_data.get("relationships", [])
relationships_by_parent = {}
relationships_by_child = {}

for rel in relationships_list:
    parent_id = rel.get("parent_org_id")
    child_id = rel.get("child_org_id")

    if parent_id:
        if parent_id not in relationships_by_parent:
            relationships_by_parent[parent_id] = []
        relationships_by_parent[parent_id].append(rel)

    if child_id:
        if child_id not in relationships_by_child:
            relationships_by_child[child_id] = []
        relationships_by_child[child_id].append(rel)

# Audit log functions - use Azure Storage or local files
def load_audit_logs():
    """Load audit logs from Azure Storage or local file"""
    if use_azure_storage and storage_service:
        audit_data = storage_service.load_audit_logs_from_blob()
        return audit_data.get("audit_logs", [])
    else:
        audit_log_file = Path(__file__).parent / "data" / "audit_log.json"
        with open(audit_log_file, 'r') as f:
            audit_data = json.load(f)
            return audit_data.get("audit_logs", [])

def save_audit_logs(audit_logs):
    """Save audit logs to Azure Storage or local file"""
    if use_azure_storage and storage_service:
        # Not used when Azure Storage is active (CRUD operations use storage_service directly)
        pass
    else:
        audit_log_file = Path(__file__).parent / "data" / "audit_log.json"
        audit_data = {"audit_logs": audit_logs}
        with open(audit_log_file, 'w') as f:
            json.dump(audit_data, f, indent=2)


def transform_entity_for_frontend(entity: dict) -> dict:
    """Transform database entity to frontend-compatible format"""
    # Extract address information
    addresses = entity.get("addresses", [])
    location = {}

    if addresses and len(addresses) > 0:
        addr = addresses[0]  # Use first address
        city = addr.get("city", "")
        province = addr.get("province_state", "")

        location = {
            "address": f"{addr.get('street_number', '')} {addr.get('street_name', '')} {addr.get('street_type', '')}".strip(),
            "city": city if city else "",
            "province": province if province else "",
            "postalCode": addr.get("postal_code", ""),
            "addressFormat": addr.get("type", ""),
            "streetNumber": addr.get("street_number", ""),
            "unitSuiteRoom": addr.get("unit_suite_room", ""),
            "streetName": addr.get("street_name", ""),
            "streetType": addr.get("street_type", ""),
            "streetDirection": addr.get("street_direction", ""),
            "country": addr.get("country", "")
        }
    else:
        # No address data - use empty strings instead of "Unknown"
        location = {
            "address": "",
            "city": "",
            "province": "",
            "postalCode": "",
            "addressFormat": "",
            "streetNumber": "",
            "unitSuiteRoom": "",
            "streetName": "",
            "streetType": "",
            "streetDirection": "",
            "country": ""
        }

    # Determine entity type
    entity_type = entity.get("entity_type", "").lower()

    # Determine status
    site_details = entity.get("site_details")
    if site_details and isinstance(site_details, dict):
        status = "Active" if site_details.get("active", True) else "Inactive"
    else:
        status = "Active"  # Default for organizations

    # Base transformed entity
    transformed = {
        "organization_id": entity.get("organization_id"),
        "name": entity.get("name", ""),
        "entity_type": entity.get("entity_type", ""),
        "type": "Hospital" if entity.get("type") == 1 else "Site",
        "status": status,
        "location": location,
        "lastUpdated": "2024-09-20T10:30:00Z",
        "createdAt": "2023-01-15T09:00:00Z",
        "notes": entity.get("notes") if entity.get("notes") else None
    }

    # Add organization-specific fields
    if entity_type == "organization":
        transformed["organization_code"] = entity.get("organization_code")
        transformed["affiliation_type"] = entity.get("affiliation_type")
        transformed["legacy"] = entity.get("legacy", False)
        transformed["sitesCount"] = len([e for e in entities_list if e.get("entity_type") == "Site"])

    # Add site-specific fields
    if entity_type == "site":
        transformed["organization_code"] = entity.get("organization_code")
        transformed["affiliation_type"] = entity.get("affiliation_type")
        transformed["legacy"] = entity.get("legacy", False)

        # Find parent organization
        parent_org = None
        for e in entities_list:
            if e.get("entity_type") == "Organization" and entity.get("name", "").startswith(e.get("name", "")):
                parent_org = e
                break

        if parent_org:
            transformed["parent_organization_id"] = parent_org.get('organization_id')
            transformed["parent_organization_name"] = parent_org.get("name", "")

    return transformed


@app.route(auth_level=func.AuthLevel.ANONYMOUS, route="hello", methods=["GET", "POST"])
def hello(req: func.HttpRequest) -> func.HttpResponse:
    logging.info('Python HTTP trigger function processed a request.')

    name = req.params.get('name')
    if not name:
        try:
            req_body = req.get_json()
        except ValueError:
            pass
        else:
            name = req_body.get('name')

    if name:
        return func.HttpResponse(f"Hello, {name}! This HTTP triggered function executed successfully.")
    else:
        return func.HttpResponse(
            "Hello! This HTTP triggered function executed successfully. Pass a name in the query string or in the request body for a personalized response.",
            status_code=200
        )

@app.route(auth_level=func.AuthLevel.ANONYMOUS, route="hello2", methods=["GET", "POST"])
def hello2(req: func.HttpRequest) -> func.HttpResponse:
    logging.info('Python HTTP trigger function hello2 processed a request.')

    message = req.params.get('message')
    if not message:
        try:
            req_body = req.get_json()
        except ValueError:
            pass
        else:
            message = req_body.get('message')

    if message:
        return func.HttpResponse(f"Hello2 received: {message}")
    else:
        return func.HttpResponse(
            "Hello2! This is the second HTTP triggered function. Pass a message in the query string or request body.",
            status_code=200
        )


@app.route(auth_level=func.AuthLevel.ANONYMOUS, route="metadata", methods=["GET"])
def get_metadata(req: func.HttpRequest) -> func.HttpResponse:
    """Get metadata about the dataset"""
    logging.info('Getting metadata')

    metadata = data.get("metadata", {})
    if not metadata:
        metadata = {
            "version": "1.0",
            "last_updated": "2024-09-30",
            "total_records": len(entities_list)
        }

    # Add current storage source information
    if use_azure_storage and storage_service:
        metadata["current_storage"] = {
            "type": "Azure Blob Storage",
            "container": container_name,
            "account": "orgregistrydata002"
        }
    else:
        metadata["current_storage"] = {
            "type": "Local Files",
            "path": "/backend/data/"
        }

    return func.HttpResponse(
        json.dumps(metadata),
        mimetype="application/json",
        status_code=200
    )


@app.route(auth_level=func.AuthLevel.ANONYMOUS, route="entities", methods=["GET"])
def get_entities(req: func.HttpRequest) -> func.HttpResponse:
    """Get all entities with pagination support"""
    logging.info('Getting entities')

    skip = int(req.params.get('skip', 0))
    limit = int(req.params.get('limit', 20))

    # Validate parameters
    if skip < 0:
        skip = 0
    if limit < 1 or limit > 10000:
        limit = 20

    total = len(entities_list)
    result = {
        "total": total,
        "skip": skip,
        "limit": limit,
        "data": entities_list[skip:skip + limit]
    }

    return func.HttpResponse(
        json.dumps(result),
        mimetype="application/json",
        status_code=200
    )


@app.route(auth_level=func.AuthLevel.ANONYMOUS, route="entities/{organization_id:int}", methods=["GET"])
def get_entity_by_id(req: func.HttpRequest) -> func.HttpResponse:
    """Get a specific entity by organization_id"""
    organization_id = int(req.route_params.get('organization_id'))
    logging.info(f'Getting entity {organization_id}')

    entity = entities_by_id.get(organization_id)
    if entity:
        return func.HttpResponse(
            json.dumps(entity),
            mimetype="application/json",
            status_code=200
        )

    return func.HttpResponse(
        json.dumps({"detail": f"Entity with organization_id {organization_id} not found"}),
        mimetype="application/json",
        status_code=404
    )


@app.route(auth_level=func.AuthLevel.ANONYMOUS, route="entities/type/{entity_type}", methods=["GET"])
def get_entities_by_type(req: func.HttpRequest) -> func.HttpResponse:
    """Filter entities by type (Organization or Site)"""
    entity_type = req.route_params.get('entity_type')
    logging.info(f'Getting entities of type {entity_type}')

    skip = int(req.params.get('skip', 0))
    limit = int(req.params.get('limit', 20))

    # Validate parameters
    if skip < 0:
        skip = 0
    if limit < 1 or limit > 10000:
        limit = 20

    filtered = entities_by_type.get(entity_type, [])

    if not filtered and entity_type not in entities_by_type:
        return func.HttpResponse(
            json.dumps({"detail": f"Entity type '{entity_type}' not found. Valid types: {list(entities_by_type.keys())}"}),
            mimetype="application/json",
            status_code=404
        )

    result = {
        "total": len(filtered),
        "skip": skip,
        "limit": limit,
        "data": filtered[skip:skip + limit]
    }

    return func.HttpResponse(
        json.dumps(result),
        mimetype="application/json",
        status_code=200
    )


@app.route(auth_level=func.AuthLevel.ANONYMOUS, route="entity/{organization_id:int}", methods=["GET"])
def get_entity_detail(req: func.HttpRequest) -> func.HttpResponse:
    """Get single entity with sites for organization view"""
    organization_id = int(req.route_params.get('organization_id'))
    logging.info(f'Getting entity detail for {organization_id}')

    entity = entities_by_id.get(organization_id)

    if not entity:
        return func.HttpResponse(
            json.dumps({"detail": f"Entity with organization_id {organization_id} not found"}),
            mimetype="application/json",
            status_code=404
        )

    # Transform the main entity
    transformed = transform_entity_for_frontend(entity)

    # Get related sites if this is an organization
    related_sites = []
    if entity.get("entity_type") == "Organization":
        # Use relationships to find child sites and organizations
        child_relationships = relationships_by_parent.get(organization_id, [])
        # Exclude self-references (parent_id == child_id)
        child_ids = [rel.get("child_org_id") for rel in child_relationships
                     if rel.get("child_org_id") != organization_id]

        for site_entity in entities_list:
            entity_type = site_entity.get("entity_type")
            if ((entity_type == "Site" or entity_type == "Organization") and
                site_entity.get("organization_id") in child_ids):
                related_sites.append(transform_entity_for_frontend(site_entity))

    result = {
        "success": True,
        "data": {
            "entity": transformed,
            "sites": related_sites
        },
        "message": f"Found entity with {len(related_sites)} related sites"
    }

    return func.HttpResponse(
        json.dumps(result),
        mimetype="application/json",
        status_code=200
    )


@app.route(auth_level=func.AuthLevel.ANONYMOUS, route="list", methods=["GET"])
def get_list(req: func.HttpRequest) -> func.HttpResponse:
    """
    Get entities in frontend-compatible format with filtering.
    Compatible with http://localhost:3000/ frontend.
    """
    logging.info('Getting list')

    page = int(req.params.get('page', 1))
    limit = int(req.params.get('limit', 50))
    type_filter = req.params.get('type', 'all')
    status = req.params.get('status')
    province = req.params.get('province')
    city = req.params.get('city')
    search = req.params.get('search')

    # Validate parameters
    if page < 1:
        page = 1
    if limit < 1 or limit > 10000:
        limit = 50

    # Start with all entities
    filtered = list(entities_list)

    # Filter by type
    if type_filter and type_filter != "all":
        if type_filter == "organizations":
            filtered = [e for e in filtered if e.get("entity_type") == "Organization"]
        elif type_filter == "sites":
            filtered = [e for e in filtered if e.get("entity_type") == "Site"]

    # Transform entities to frontend format
    transformed_entities = [transform_entity_for_frontend(e) for e in filtered]

    # Apply filters on transformed data
    if status:
        transformed_entities = [e for e in transformed_entities if e.get("status") == status]

    if province:
        transformed_entities = [e for e in transformed_entities
                              if e.get("location", {}).get("province") == province]

    if city:
        city_lower = city.lower()
        transformed_entities = [e for e in transformed_entities
                              if city_lower in e.get("location", {}).get("city", "").lower()]

    if search:
        search_lower = search.lower()
        transformed_entities = [
            e for e in transformed_entities
            if (search_lower in e.get("name", "").lower() or
                search_lower in str(e.get("organization_id", "")).lower() or
                search_lower in e.get("location", {}).get("city", "").lower())
        ]

    # Pagination
    total = len(transformed_entities)
    start_idx = (page - 1) * limit
    end_idx = start_idx + limit
    paginated = transformed_entities[start_idx:end_idx]

    # Count entity types
    org_count = len([e for e in transformed_entities if e.get("entity_type") == "Organization"])
    site_count = len([e for e in transformed_entities if e.get("entity_type") == "Site"])

    result = {
        "success": True,
        "data": paginated,
        "pagination": {
            "page": page,
            "limit": limit,
            "total": total,
            "totalPages": (total + limit - 1) // limit if limit > 0 else 1
        },
        "message": f"Found {total} entities ({org_count} organizations, {site_count} sites)",
        "error": None
    }

    return func.HttpResponse(
        json.dumps(result),
        mimetype="application/json",
        status_code=200
    )


@app.route(auth_level=func.AuthLevel.ANONYMOUS, route="relationships", methods=["GET"])
def get_relationships(req: func.HttpRequest) -> func.HttpResponse:
    """Get all parent-child relationships with pagination"""
    logging.info('Getting relationships')

    skip = int(req.params.get('skip', 0))
    limit = int(req.params.get('limit', 100))

    # Validate parameters
    if skip < 0:
        skip = 0
    if limit < 1 or limit > 10000:
        limit = 100

    total = len(relationships_list)
    paginated = relationships_list[skip:skip + limit]

    result = {
        "success": True,
        "data": paginated,
        "total": total,
        "skip": skip,
        "limit": limit,
        "message": f"Found {total} relationships"
    }

    return func.HttpResponse(
        json.dumps(result),
        mimetype="application/json",
        status_code=200
    )


@app.route(auth_level=func.AuthLevel.ANONYMOUS, route="relationships/parent/{parent_id:int}", methods=["GET"])
def get_relationships_by_parent(req: func.HttpRequest) -> func.HttpResponse:
    """Get all relationships where the given ID is the parent organization"""
    parent_id = int(req.route_params.get('parent_id'))
    logging.info(f'Getting relationships for parent {parent_id}')

    relationships = relationships_by_parent.get(parent_id, [])

    if not relationships:
        result = {
            "success": True,
            "data": [],
            "total": 0,
            "message": f"No relationships found for parent_id {parent_id}"
        }
    else:
        result = {
            "success": True,
            "data": relationships,
            "total": len(relationships),
            "message": f"Found {len(relationships)} child relationships for parent_id {parent_id}"
        }

    return func.HttpResponse(
        json.dumps(result),
        mimetype="application/json",
        status_code=200
    )


@app.route(auth_level=func.AuthLevel.ANONYMOUS, route="relationships/child/{child_id:int}", methods=["GET"])
def get_relationships_by_child(req: func.HttpRequest) -> func.HttpResponse:
    """Get all relationships where the given ID is the child organization"""
    child_id = int(req.route_params.get('child_id'))
    logging.info(f'Getting relationships for child {child_id}')

    relationships = relationships_by_child.get(child_id, [])

    if not relationships:
        result = {
            "success": True,
            "data": [],
            "total": 0,
            "message": f"No relationships found for child_id {child_id}"
        }
    else:
        result = {
            "success": True,
            "data": relationships,
            "total": len(relationships),
            "message": f"Found {len(relationships)} parent relationships for child_id {child_id}"
        }

    return func.HttpResponse(
        json.dumps(result),
        mimetype="application/json",
        status_code=200
    )


@app.route(auth_level=func.AuthLevel.ANONYMOUS, route="audit-logs", methods=["GET", "POST"])
def audit_logs(req: func.HttpRequest) -> func.HttpResponse:
    """Get all audit logs with pagination or create new audit log"""

    if req.method == "GET":
        logging.info('Getting audit logs')
        skip = int(req.params.get('skip', 0))
        limit = int(req.params.get('limit', 50))

        # Validate parameters
        if skip < 0:
            skip = 0
        if limit < 1 or limit > 1000:
            limit = 50

        audit_logs_data = load_audit_logs()
        total = len(audit_logs_data)

        result = {
            "success": True,
            "total": total,
            "skip": skip,
            "limit": limit,
            "data": audit_logs_data[skip:skip + limit]
        }

        return func.HttpResponse(
            json.dumps(result),
            mimetype="application/json",
            status_code=200
        )

    elif req.method == "POST":
        logging.info('Creating audit log')
        try:
            audit_log = req.get_json()
        except ValueError:
            return func.HttpResponse(
                json.dumps({"success": False, "message": "Invalid JSON"}),
                mimetype="application/json",
                status_code=400
            )

        # Create new audit log entry
        new_log = {
            "ACTION": audit_log.get("ACTION"),
            "CREATED": datetime.datetime.now().isoformat(),
            "ENTITY_CLASS": audit_log.get("ENTITY_CLASS"),
            "ENTITY_ID": audit_log.get("ENTITY_ID"),
            "NEW_VALUE": audit_log.get("NEW_VALUE"),
            "OLD_VALUE": audit_log.get("OLD_VALUE"),
            "PROPERTY": audit_log.get("PROPERTY"),
            "USERNAME": audit_log.get("USERNAME")
        }

        # Save using Azure Storage or local file
        if use_azure_storage and storage_service:
            # Use Azure Storage service
            new_log = storage_service.save_audit_log_to_blob(new_log)
        else:
            # Use local file
            audit_logs_data = load_audit_logs()
            max_id = max([log.get("AUDIT_LOG_ID", 0) for log in audit_logs_data], default=0)
            new_log["AUDIT_LOG_ID"] = max_id + 1
            audit_logs_data.append(new_log)
            save_audit_logs(audit_logs_data)

        result = {
            "success": True,
            "message": "Audit log entry created successfully",
            "data": new_log
        }

        return func.HttpResponse(
            json.dumps(result),
            mimetype="application/json",
            status_code=201
        )


@app.route(auth_level=func.AuthLevel.ANONYMOUS, route="audit-logs/{audit_log_id:int}", methods=["GET", "PUT", "DELETE"])
def audit_log_by_id(req: func.HttpRequest) -> func.HttpResponse:
    """Get, update or delete a specific audit log entry by AUDIT_LOG_ID"""
    audit_log_id = int(req.route_params.get('audit_log_id'))

    if req.method == "GET":
        logging.info(f'Getting audit log {audit_log_id}')
        audit_logs_data = load_audit_logs()

        for log in audit_logs_data:
            if log.get("AUDIT_LOG_ID") == audit_log_id:
                return func.HttpResponse(
                    json.dumps({"success": True, "data": log}),
                    mimetype="application/json",
                    status_code=200
                )

        return func.HttpResponse(
            json.dumps({"detail": f"Audit log with ID {audit_log_id} not found"}),
            mimetype="application/json",
            status_code=404
        )

    elif req.method == "PUT":
        logging.info(f'Updating audit log {audit_log_id}')
        try:
            updates = req.get_json()
        except ValueError:
            return func.HttpResponse(
                json.dumps({"success": False, "message": "Invalid JSON"}),
                mimetype="application/json",
                status_code=400
            )

        # Update using Azure Storage or local file
        if use_azure_storage and storage_service:
            # Use Azure Storage service
            try:
                updated_log = storage_service.update_audit_log_in_blob(audit_log_id, updates)
                return func.HttpResponse(
                    json.dumps({
                        "success": True,
                        "message": "Audit log entry updated successfully",
                        "data": updated_log
                    }),
                    mimetype="application/json",
                    status_code=200
                )
            except ValueError as e:
                return func.HttpResponse(
                    json.dumps({"detail": str(e)}),
                    mimetype="application/json",
                    status_code=404
                )
        else:
            # Use local file
            audit_logs_data = load_audit_logs()
            for i, log in enumerate(audit_logs_data):
                if log.get("AUDIT_LOG_ID") == audit_log_id:
                    # Update fields
                    if "ACTION" in updates:
                        log["ACTION"] = updates["ACTION"]
                    if "NEW_VALUE" in updates:
                        log["NEW_VALUE"] = updates["NEW_VALUE"]
                    if "OLD_VALUE" in updates:
                        log["OLD_VALUE"] = updates["OLD_VALUE"]
                    if "PROPERTY" in updates:
                        log["PROPERTY"] = updates["PROPERTY"]
                    if "USERNAME" in updates:
                        log["USERNAME"] = updates["USERNAME"]

                    # Save changes
                    audit_logs_data[i] = log
                    save_audit_logs(audit_logs_data)

                    return func.HttpResponse(
                        json.dumps({
                            "success": True,
                            "message": "Audit log entry updated successfully",
                            "data": log
                        }),
                        mimetype="application/json",
                        status_code=200
                    )

            return func.HttpResponse(
                json.dumps({"detail": f"Audit log with ID {audit_log_id} not found"}),
                mimetype="application/json",
                status_code=404
            )

    elif req.method == "DELETE":
        logging.info(f'Deleting audit log {audit_log_id}')

        # Delete using Azure Storage or local file
        if use_azure_storage and storage_service:
            # Use Azure Storage service
            try:
                storage_service.delete_audit_log_from_blob(audit_log_id)
                return func.HttpResponse(
                    json.dumps({
                        "success": True,
                        "message": "Audit log entry deleted successfully",
                        "deleted_id": audit_log_id
                    }),
                    mimetype="application/json",
                    status_code=200
                )
            except ValueError as e:
                return func.HttpResponse(
                    json.dumps({"detail": str(e)}),
                    mimetype="application/json",
                    status_code=404
                )
        else:
            # Use local file
            audit_logs_data = load_audit_logs()
            for i, log in enumerate(audit_logs_data):
                if log.get("AUDIT_LOG_ID") == audit_log_id:
                    del audit_logs_data[i]
                    save_audit_logs(audit_logs_data)

                    return func.HttpResponse(
                        json.dumps({
                            "success": True,
                            "message": "Audit log entry deleted successfully",
                            "deleted_id": audit_log_id
                        }),
                        mimetype="application/json",
                        status_code=200
                    )

            return func.HttpResponse(
                json.dumps({"detail": f"Audit log with ID {audit_log_id} not found"}),
                mimetype="application/json",
                status_code=404
            )


@app.route(auth_level=func.AuthLevel.ANONYMOUS, route="audit-logs/entity/{entity_id:int}", methods=["GET"])
def audit_logs_by_entity(req: func.HttpRequest) -> func.HttpResponse:
    """Get all audit logs for a specific ENTITY_ID"""
    entity_id = int(req.route_params.get('entity_id'))
    logging.info(f'Getting audit logs for entity {entity_id}')

    skip = int(req.params.get('skip', 0))
    limit = int(req.params.get('limit', 100))

    # Validate parameters
    if skip < 0:
        skip = 0
    if limit < 1 or limit > 1000:
        limit = 100

    audit_logs_data = load_audit_logs()

    # Filter by entity_id
    filtered = [log for log in audit_logs_data if log.get("ENTITY_ID") == entity_id]

    result = {
        "success": True,
        "entity_id": entity_id,
        "total": len(filtered),
        "skip": skip,
        "limit": limit,
        "data": filtered[skip:skip + limit]
    }

    return func.HttpResponse(
        json.dumps(result),
        mimetype="application/json",
        status_code=200
    )
