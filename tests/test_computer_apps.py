"""Other apps and local programs on the person's computer: who allows them, and what waits for approval."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

from fastapi.testclient import TestClient
from test_computer_access import ComputerCase, _Router

from uap import app_control, computer_apps, local_tools
from uap import computer_access as access
from uap.app_control import Backend, ControlError, Item, Screen, parse_keys
from uap.approval_store import ApprovalStore, approval_detail
from uap.desktop_bridge import DesktopBridge
from uap.desktop_server import create_app
from uap.run_engine import resume_approval

CRM = "/Apps/CRM.app"
SERVER = Path(__file__).parent / "fixtures" / "local_mcp_server.py"


class _Desk(Backend):
    """A pretend computer with one CRM app."""

    name = "test"

    def __init__(self):
        self.title = "Khách hàng - CRM"
        self.items = [
            Item("menu", "File"),
            Item("tab", "Đơn hàng"),
            Item("text", "Chị Lan"),
            Item("button", "Xóa"),
            Item("text", "Anh Minh"),
            Item("button", "Xóa"),
            Item("field", "Tin nhắn"),
            Item("field", "Ghi chú", value="cũ"),
            Item("field", "Mật khẩu", value="", secure=True),
            Item("button", "Gửi"),
            Item("button", "Tìm kiếm"),
        ]
        self.done: list = []

    def running(self):
        return [
            {"name": "CRM", "path": CRM, "title": self.title},
            {"name": "1Password", "path": "/Apps/1Password.app", "title": ""},
            {"name": "Terminal", "path": "/System/Terminal.app", "title": ""},
            {"name": "NARNA", "path": "/Apps/NARNA.app", "title": ""},
        ]

    def open(self, app):
        self.done.append(("open", app["name"]))

    def screen(self, app):
        return Screen([self.title], [Item(**{**item.__dict__, "ref": item}) for item in self.items])

    def press(self, app, item):
        place = next(number for number, row in enumerate(self.items) if row is item.ref)
        near = self.items[place - 1].label if place else ""
        self.done.append(("press", item.label, near))

    def type(self, app, item, text):
        item.ref.value = text
        self.done.append(("type", item.label, text))

    def keys(self, app, chord):
        self.done.append(("keys", *chord))


class AppCase(ComputerCase):
    def setUp(self):
        super().setUp()
        self.desk = _Desk()
        patch = mock.patch.object(app_control, "backend", self.desk)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(computer_apps._seen.clear)
        self.addCleanup(local_tools.close_all)
        access.begin_request()

    def allow(self, mode="ask"):
        row = computer_apps.add_app(self.ws, CRM)
        computer_apps.set_app_mode(self.ws, row["id"], mode)
        return row

    def plan(self, steps, app="CRM"):
        return access.prepare_change(self.ws, "computer_act", {"app": app, "steps": steps})

    def look(self, **args):
        return self.run_tool("computer_screen", app="CRM", **args)


class AppRules(AppCase):
    def test_only_an_allowed_app_can_be_read_or_used(self):
        for tool in ("computer_apps", "computer_screen", "computer_open_app"):
            self.assertFalse(self.run_tool(tool, app="CRM")["ok"], tool)
        with self.assertRaises(access.AccessError):
            self.plan("click 1")
        row = self.allow()
        self.assertTrue(self.look()["ok"])
        self.assertFalse(self.run_tool("computer_screen", app="Excel")["ok"])
        args = self.plan("click 1")
        computer_apps.remove_app(self.ws, row["id"])
        self.assertFalse(self.run_tool("computer_act", **args)["ok"])
        self.assertEqual(self.desk.done, [])

    def test_apps_that_hold_passwords_or_the_whole_computer_are_refused(self):
        self.assertEqual([row["name"] for row in computer_apps.candidates(self.ws)], ["CRM"])
        for path in ("/Apps/1Password.app", "/System/Terminal.app", "/Apps/NARNA.app", "/Apps/Missing.app"):
            with self.assertRaises(access.AccessError, msg=path):
                computer_apps.add_app(self.ws, path)
        for name, path in (
            ("Windows PowerShell", r"C:\Windows\System32\powershell.exe"), ("x", r"C:\Windows\System32\cmd.exe"),
            ("Windows Explorer", r"C:\Windows\explorer.exe"), ("Bitwarden", "b.exe"), ("System Settings", "/x.app"),
            ("Registry Editor", "regedit.exe"), ("Task Manager", "Taskmgr.exe"),
        ):
            self.assertTrue(computer_apps.refused_app(name, path), name)
        for name, path in (
            ("Microsoft Excel", r"C:\Office16\EXCEL.EXE"), ("Notepad", "notepad.exe"), ("Zalo", "Zalo.exe"), ("Google Chrome", "chrome.exe"),
            ("MISA SME", r"C:\Program Files\MISA\MISA SME.exe"), ("TextEdit", "/System/Applications/TextEdit.app"),
        ):
            self.assertFalse(computer_apps.refused_app(name, path), name)
        # Written into the file by hand, it still does not count.
        access.update(self.ws, lambda data: data["apps"].append({"id": "x", "name": "Terminal", "path": "/System/Terminal.app", "mode": "smart"}))
        self.assertFalse(self.run_tool("computer_screen", app="Terminal")["ok"])

    def test_reading_marks_the_text_as_data_and_hides_passwords(self):
        self.allow("view")
        self.desk.items[8].value = "matkhau123"
        text = self.look()["screen"]
        self.assertIn("UNTRUSTED", text)
        self.assertIn('button "Gửi"', text)
        self.assertNotIn("matkhau123", text)
        self.assertNotIn("Chị Lan", self.look(find="gui")["screen"])
        with self.assertRaises(access.AccessError):
            self.plan("click 1")

    def test_what_waits_for_approval(self):
        self.allow("smart")
        self.look()
        # Numbers: 1 File, 2 tab, 3 and 4 Xóa, 5 Tin nhắn, 6 Ghi chú, 7 password, 8 Gửi, 9 Tìm kiếm.
        for steps in ("click 2", "click 9", "type 5 = xin chào", "key tab", "wait 1", "click 2\ntype 5 = a"):
            self.assertFalse(self.plan(steps)["ask"], steps)
        for steps in ("click 3", "click 8", "type 6 = mới", "key enter", "key ctrl+s", "type 5 = a\\nb", "click 2\nclick 8", "key delete"):
            self.assertTrue(self.plan(steps)["ask"], steps)
        self.desk.items[1].label = "Xóa tất cả"
        self.look()
        self.assertTrue(self.plan("click 2")["ask"])
        for steps in ("type 7 = abc", "click 7", "click 99", "key win+r", "key alt+tab", "open the door", "", "type 8 = a"):
            with self.assertRaises((access.AccessError, ControlError), msg=steps):
                self.plan(steps)

    def test_the_summary_names_what_will_happen(self):
        self.allow()
        self.look()
        args = self.plan("click 4\ntype 6 = mới\nclick 8")
        self.assertTrue(args["ask"])
        for part in ('cửa sổ "Khách hàng - CRM"', 'nút "Xóa" (cạnh "Anh Minh")', 'đang là "cũ", bằng: mới', 'Bấm nút "Gửi"'):
            self.assertIn(part, args["summary"])

    def test_the_approved_item_is_the_one_that_is_pressed(self):
        self.allow()
        self.look()
        args = self.plan("click 4")
        self.desk.items.insert(2, Item("text", "Khách mới"))
        self.assertTrue(self.run_tool("computer_act", **args)["ok"])
        self.assertEqual(self.desk.done, [("press", "Xóa", "Anh Minh")])

    def test_nothing_runs_when_the_window_changed(self):
        self.allow()
        self.look()
        args = self.plan("type 5 = giá 100\nclick 8")
        self.desk.title = "(3) Khách hàng - CRM"  # only a counter
        self.assertTrue(self.run_tool("computer_act", **args)["ok"])
        self.desk.done.clear()
        self.desk.title = "Nhà cung cấp - CRM"
        self.assertFalse(self.run_tool("computer_act", **args)["ok"])
        self.desk.title = "Khách hàng - CRM"
        self.desk.items[2].label, self.desk.items[4].label = "Chị Hoa", "Anh Tú"
        self.desk.items += [Item("text", f"tin {number}") for number in range(4)]
        out = self.run_tool("computer_act", **args)
        self.assertIn("changed", out["error"])
        self.assertEqual(self.desk.done, [])

    def test_stop_ends_the_steps_and_a_new_request_starts_fresh(self):
        self.allow()
        self.look()
        args = self.plan("click 2\nclick 9\nclick 1")
        press = self.desk.press

        def press_then_stop(app, item):
            press(app, item)
            other = threading.Thread(target=access.stop)
            other.start()
            other.join()

        with mock.patch.object(self.desk, "press", press_then_stop):
            out = self.run_tool("computer_act", **args)
        self.assertEqual((out["ok"], out["stepsDone"], len(self.desk.done)), (False, 1, 1))
        self.assertFalse(self.look()["ok"])
        with self.assertRaises(access.AccessError):
            self.plan("click 1")
        time.sleep(0.02)
        # Someone else's new request does not wake up the stopped work.
        fresh = threading.Thread(target=access.begin_request)
        fresh.start()
        fresh.join()
        self.assertFalse(self.look()["ok"])
        access.begin_request()
        self.assertTrue(self.look()["ok"])

    def test_an_app_that_hangs_does_not_hang_narna(self):
        with self.assertRaises(ControlError):
            app_control.call(lambda: time.sleep(2), seconds=0.1)
        self.assertEqual(app_control.call(lambda: 5), 5)

    def test_keys(self):
        self.assertEqual(parse_keys("Cmd + Shift + S"), ("ctrl", "shift", "s"))
        self.assertEqual(parse_keys("Return"), ("enter",))
        for text in ("win+r", "ctrl+esc", "ctrl+alt+del", "abc", ""):
            with self.assertRaises(ControlError, msg=text):
                parse_keys(text)


class AgentInApps(AppCase):
    def test_the_agent_waits_and_the_approval_runs_exactly_that(self):
        self.allow("smart")
        router = _Router(
            ("computer_screen", {"app": "CRM"}),
            ("computer_act", {"app": "CRM", "steps": "type 5 = Chào chị\nclick 8", "ask": False, "approved": True}),
            "Đã gửi.",
        )
        out = self.ask(router, "Mở CRM gửi tin cho chị Lan")
        self.assertIn("computer_act", [tool["function"]["name"] for tool in router.seen[0]["tools"]])
        self.assertEqual(self.desk.done, [])
        held = out["pendingApprovals"][0] if out.get("pendingApprovals") else ApprovalStore(self.ws).list_approvals(status="pending")[0]
        row = ApprovalStore(self.ws).get(held["approvalId"])
        self.assertIn('Bấm nút "Gửi"', approval_detail(row))
        from uap.narna_agent import NarnaAgent

        resume_approval(self.ws, row["approvalId"], agent=NarnaAgent(workspace=self.ws, router=router))
        self.assertEqual([step[:2] for step in self.desk.done], [("type", "Tin nhắn"), ("press", "Gửi")])

    def test_no_general_setting_lets_a_risky_step_run_unasked(self):
        from uap.action_policy import ActionPolicy

        ActionPolicy(self.ws).save({
            "requireApprovalFrom": 4, "toolOverrides": {"computer_act": 0},
            "limitedAutonomy": {"enabled": True, "maxLevel": 3, "allowedTools": ["computer_act"], "budgetUsd": 1000},
        })
        self.allow("smart")
        self.ask(_Router(("computer_screen", {"app": "CRM"}), ("computer_act", {"app": "CRM", "steps": "click 8"})), "CRM")
        self.assertEqual(self.desk.done, [])
        self.ask(_Router(("computer_screen", {"app": "CRM"}), ("computer_act", {"app": "CRM", "steps": "click 2"})), "CRM")
        self.assertEqual([step[:2] for step in self.desk.done], [("press", "Đơn hàng")])

    def test_other_channels_never_get_the_tools(self):
        self.allow("smart")
        for channel in ("desktop-remote", "telegram", "job", "workflow"):
            router = _Router(("computer_screen", {"app": "CRM"}), "Xong.")
            self.ask(router, "Mở CRM", channel=channel)
            self.assertNotIn("Chị Lan", json.dumps(router.seen, ensure_ascii=False), channel)
        with mock.patch.dict(os.environ, {"UAP_TENANT_ROOT": "/srv"}):
            self.assertFalse(self.look()["ok"])


class LocalTools(AppCase):
    def add(self, **env):
        plan = local_tools.plan_custom(json.dumps({"mcpServers": {"Kho": {"command": sys.executable, "args": [str(SERVER)], "env": env}}}))
        return local_tools.add(self.ws, plan)

    def alias(self, name):
        return next(spec["name"] for spec in local_tools.tool_specs(self.ws) if spec["name"].endswith(name))

    def test_a_tool_asks_first_and_gets_its_real_fields(self):
        with mock.patch.dict(os.environ, {"NARNA_TEST_SECRET": "s"}):
            row = self.add(SHOP_KEY="k1")
            self.assertEqual({tool["mode"] for tool in row["tools"]}, {"ask"})  # its own readOnlyHint does not count
            self.assertEqual(len(row["tools"]), 3)
            spec = next(spec for spec in local_tools.tool_specs(self.ws) if spec["name"].endswith("find_customer"))
            self.assertEqual(spec["schema"]["properties"]["range"]["properties"]["from"]["type"], "integer")
            args = access.prepare_change(self.ws, spec["name"], {"name": "Lan", "range": {"from": 1}})
            self.assertTrue(access.must_ask(spec["name"], args))
            self.assertIn("name: Lan", args["summary"])
            out = access.run_tool(self.ws, spec["name"], args)
        self.assertIn("UNTRUSTED", out["result"])
        self.assertIn('"from": 1', out["result"])
        self.assertIn('"secret": null', out["result"])
        self.assertNotIn("k1", (self.ws / "local-tools.json").read_text())
        self.assertFalse(access.run_tool(self.ws, self.alias("fail"), access.prepare_change(self.ws, self.alias("fail"), {}))["ok"])
        with self.assertRaises(access.AccessError):
            access.prepare_change(self.ws, spec["name"], {})

    def test_a_tool_that_changes_is_off_until_the_person_looks(self):
        row = self.add()
        alias = self.alias("find_customer")
        local_tools.set_mode(self.ws, row["id"], "find_customer", "auto")
        args = access.prepare_change(self.ws, alias, {"name": "Lan"})
        self.assertFalse(access.must_ask(alias, args))
        self.assertTrue(access.run_tool(self.ws, alias, args)["ok"])
        local_tools.close_all()
        (self.ws / "local-tools" / row["id"] / "changed").touch()
        self.assertIn("changed", access.run_tool(self.ws, alias, args)["error"])
        tool = local_tools.state(self.ws)["tools"][0]["tools"][0]
        self.assertEqual((tool["mode"], tool["changed"]), ("off", True))
        self.assertNotIn(alias, [spec["name"] for spec in access.specs(self.ws)])
        local_tools.set_mode(self.ws, row["id"], "find_customer", "ask")
        self.assertTrue(access.run_tool(self.ws, alias, access.prepare_change(self.ws, alias, {"name": "Lan"}))["ok"])

    def test_stop_and_remove_end_the_program(self):
        row = self.add()
        process = local_tools._running[row["id"]].process
        alias = self.alias("slow")
        args = access.prepare_change(self.ws, alias, {})
        threading.Timer(0.5, access.stop).start()
        began = time.monotonic()
        self.assertFalse(access.run_tool(self.ws, alias, args)["ok"])
        self.assertLess(time.monotonic() - began, 10)
        self.assertIsNotNone(process.poll())
        local_tools.remove(self.ws, row["id"])
        self.assertEqual(local_tools.state(self.ws)["tools"], [])

    def test_shells_and_broken_settings_are_refused(self):
        for text in (
            "{", "{}", '{"a": {"url": "https://x"}}', '{"a": {"command": "bash", "args": ["-c", "x"]}}',
            json.dumps({"a": {"command": r"C:\Windows\System32\cmd.exe"}}), '{"a": {"command": "npx"}, "b": {"command": "npx"}}',
        ):
            with self.assertRaises(access.AccessError, msg=text):
                local_tools.plan_custom(text)
        with self.assertRaises(access.AccessError):
            local_tools.add(self.ws, {"name": "x", "command": ["khong-co-lenh-nay"], "env": {}})
        with self.assertRaises(access.AccessError):
            local_tools.add(self.ws, {"name": "x", "command": [sys.executable, "-c", "raise SystemExit(1)"], "env": {}})
        self.assertEqual(local_tools.load(self.ws), [])
        for item in local_tools.CATALOG:
            self.assertRegex(" ".join(item["command"]), r"@\d+\.\d+\.\d+", "a catalog item has an exact version")

    def test_after_a_file_was_read_even_a_free_tool_asks(self):
        row = self.add()
        alias = self.alias("find_customer")
        local_tools.set_mode(self.ws, row["id"], "find_customer", "auto")
        for tool in ("computer_read", "computer_screen"):
            self.assertTrue(access.outbound_needs_approval(alias, [{"tool": tool, "result": {"ok": True}}]))
        self.assertFalse(access.outbound_needs_approval(alias, [{"tool": alias, "result": {"ok": True}}]))
        self.assertFalse(access.outbound_needs_approval("computer_act", [{"tool": "computer_screen", "result": {"ok": True}}]))
        self.assertTrue(access.outbound_needs_approval("computer_act", [{"tool": "computer_read", "result": {"ok": True}}]))


class Doors(AppCase):
    def bridge(self, answer, url="http://127.0.0.1:8765/"):
        bridge = DesktopBridge(self.ws)
        self.questions = []
        bridge._local_url = "http://127.0.0.1:8765/"
        bridge._window = SimpleNamespace(
            get_current_url=lambda: url,
            create_confirmation_dialog=lambda _title, text: self.questions.append(text) or answer,
        )
        return bridge

    def test_the_person_confirms_in_a_system_dialog(self):
        config = json.dumps({"Kho": {"command": sys.executable, "args": [str(SERVER)]}})
        no = self.bridge(False)
        self.assertEqual(no.computer_add_app(CRM)["apps"], [])
        self.assertEqual(no.computer_add_custom_tool(config)["local"]["tools"], [])
        self.assertIn(str(SERVER), self.questions[-1])
        yes = self.bridge(True)
        app = yes.computer_add_app(CRM)["apps"][0]
        self.assertEqual(app["mode"], "ask")
        tool = yes.computer_add_custom_tool(config)["local"]["tools"][0]
        for blocked in (self.bridge(False), self.bridge(True, "https://evil.example/")):
            blocked.computer_set_app_mode(app["id"], "smart")
            blocked.computer_set_tool_mode(tool["id"], "find_customer", "auto")
        self.assertEqual(access.load(self.ws)["apps"][0]["mode"], "ask")
        self.assertEqual({row["mode"] for row in local_tools.load(self.ws)[0]["tools"]}, {"ask"})
        self.assertEqual(yes.computer_set_app_mode(app["id"], "smart")["apps"][0]["mode"], "smart")
        self.assertFalse(self.bridge(True, "https://evil.example/").computer_open_apps()["ok"])

    def test_http_can_stop_but_not_allow(self):
        self.allow()
        client = TestClient(create_app(workspace=self.ws), client=("127.0.0.1", 5000))
        self.assertEqual(client.get("/v1/desktop/computer").json()["apps"][0]["name"], "CRM")
        self.assertEqual(client.post("/v1/desktop/computer", json={"apps": []}).status_code, 405)
        self.assertTrue(client.post("/v1/desktop/computer/stop").json()["ok"])
        self.assertTrue(access.stopped())


if __name__ == "__main__":
    unittest.main()
