"""Role-aware catalogue of operations exposed to the TEE AI assistant.

This registry is descriptive only: every eventual tool executor must still call
the existing service layer and enforce authorization at execution time.
"""

from app.api.dependencies.auth import (
    ADMIN_ROLES,
    MANAGEMENT_ROLES,
    OPERATIONS_ROLES,
    normalize_role,
)

WORKER_ROLES = frozenset({"worker", "field worker"})

TOOL_DEFINITIONS = (
    {
        "name": "list_inventory",
        "description": "Retrieve inventory items and current stock levels.",
        "method": "GET",
        "path": "/api/inventory",
        "roles": OPERATIONS_ROLES,
        "read_only": True,
    },
    {
        "name": "create_inventory_item",
        "description": "Create a new inventory item.",
        "method": "POST",
        "path": "/api/inventory/items",
        "roles": OPERATIONS_ROLES,
        "read_only": False,
    },
    {
        "name": "list_suppliers",
        "description": "Retrieve registered suppliers.",
        "method": "GET",
        "path": "/api/suppliers",
        "roles": OPERATIONS_ROLES,
        "read_only": True,
    },
    {
        "name": "create_supplier",
        "description": "Register a supplier.",
        "method": "POST",
        "path": "/api/suppliers",
        "roles": OPERATIONS_ROLES,
        "read_only": False,
    },
    {
        "name": "update_supplier",
        "description": "Update an existing supplier.",
        "method": "PUT",
        "path": "/api/suppliers/{supplier_id}",
        "roles": OPERATIONS_ROLES,
        "read_only": False,
    },
    {
        "name": "delete_supplier",
        "description": "Delete an existing supplier.",
        "method": "DELETE",
        "path": "/api/suppliers/{supplier_id}",
        "roles": MANAGEMENT_ROLES,
        "read_only": False,
        "requires_confirmation": True,
    },
    {
        "name": "list_tasks",
        "description": "Retrieve estate tasks.",
        "method": "GET",
        "path": "/api/tasks",
        "roles": OPERATIONS_ROLES,
        "read_only": True,
    },
    {
        "name": "create_task",
        "description": "Create and assign a task to workers and a plantation block.",
        "method": "POST",
        "path": "/api/tasks",
        "roles": OPERATIONS_ROLES,
        "read_only": False,
    },
    {
        "name": "update_task",
        "description": "Update an existing task.",
        "method": "PUT",
        "path": "/api/tasks/{task_id}",
        "roles": OPERATIONS_ROLES,
        "read_only": False,
    },
    {
        "name": "delete_task",
        "description": "Delete an existing task.",
        "method": "DELETE",
        "path": "/api/tasks/{task_id}",
        "roles": OPERATIONS_ROLES,
        "read_only": False,
        "requires_confirmation": True,
    },
    {
        "name": "list_workers",
        "description": "Retrieve workers in the estate.",
        "method": "GET",
        "path": "/api/workers",
        "roles": OPERATIONS_ROLES,
        "read_only": True,
    },
    {
        "name": "list_my_tasks",
        "description": "Retrieve tasks assigned to the authenticated worker.",
        "method": "GET",
        "path": "/api/workers/{current_worker_id}/tasks",
        "roles": WORKER_ROLES,
        "read_only": True,
        "resource_scope": "self",
    },
)


def get_available_tools(role: str) -> list[dict]:
    """Return public tool metadata available to a normalized user role."""
    normalized_role = normalize_role(role)
    available = []

    for definition in TOOL_DEFINITIONS:
        if normalized_role not in definition["roles"]:
            continue

        available.append(
            {
                key: value
                for key, value in definition.items()
                if key != "roles"
            }
        )

    return available
