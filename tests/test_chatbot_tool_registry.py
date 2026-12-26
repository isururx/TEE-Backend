import unittest

from app.api.chatbot.tool_registry import get_available_tools


class ChatbotToolRegistryTests(unittest.TestCase):
    def test_worker_only_receives_personal_task_tool(self):
        tools = get_available_tools("Worker")
        names = {tool["name"] for tool in tools}

        self.assertEqual(names, {"list_my_tasks"})
        self.assertTrue(all(tool.get("resource_scope") == "self" for tool in tools))

    def test_supervisor_can_access_operations_tools_but_not_supplier_delete(self):
        names = {tool["name"] for tool in get_available_tools("Supervisor")}

        self.assertIn("list_inventory", names)
        self.assertIn("create_task", names)
        self.assertNotIn("delete_supplier", names)

    def test_manager_can_delete_supplier(self):
        names = {tool["name"] for tool in get_available_tools("Manager")}
        self.assertIn("delete_supplier", names)

    def test_admin_receives_management_tools(self):
        names = {tool["name"] for tool in get_available_tools("Admin")}
        self.assertIn("delete_supplier", names)
        self.assertIn("delete_task", names)

    def test_unknown_role_receives_no_tools(self):
        self.assertEqual(get_available_tools("visitor"), [])
