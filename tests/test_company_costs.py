"""Company runs are paid for in the ledger, stop at the monthly cap, and only use the departments they need."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from uap.agent_tasks import TaskStore
from uap.company_customize import get_customization, publish, save_draft
from uap.company_execution import BUDGET_REASON, split_plan
from uap.company_store import CompanyStore
from uap.company_templates import list_company_templates
from uap.agent_templates import ensure_all_templates, get_template, list_templates
from uap.cost_ledger import CostLedger, estimate_usd
from uap.metered_router import MeteredRouter
from uap.model_router import RouterResult
from uap.online_sales_roles import ONLINE_SALES_ROLES, role_for_department
from uap.run_checker import made_up_experience
from uap.sandbox_worker import run_job


class FakeRouter:
    """Answers as the CEO, a department, or the grader, by what the prompt asks for."""

    provider = "gemini"
    models = {"reason": "gemini-3.5-flash-lite"}
    posts = "### Bài 1 | Facebook | Áo thun\nĐây là kết quả hoàn chỉnh của phòng [chủ điền đặc điểm]\n---\nXin phép chờ anh duyệt."
    calendar = "Ngày 1: Bài 1. Đây là kết quả hoàn chỉnh của phòng."

    def __init__(self, skip: dict[str, str] | None = None) -> None:
        self.skip = skip or {}
        self.prompts: list[str] = []

    def pick_model(self, task: str) -> str:
        return "gemini-3.5-flash-lite"

    def capabilities(self, task: str = "reason") -> dict:
        return {"contextChars": 200000, "tools": True, "thinking": False}

    def complete(self, *, messages, **_kwargs):
        prompt = str(messages[-1]["content"])
        self.prompts.append(prompt)
        if "You check another agent's work" in prompt:
            total = prompt.count('"n":')
            text = json.dumps({"results": [
                {"n": n, "passed": True, "evidence": "answer:Đây là kết quả hoàn chỉnh của phòng", "fix": ""}
                for n in range(1, total + 1)
            ]})
        elif "Create a short plan" in prompt:
            text = "Kế hoạch.\n```json\n" + json.dumps({"criteria": {}, "skip": self.skip}, ensure_ascii=False) + "\n```"
        elif "### Bài 1 | Facebook" in prompt:
            text = self.posts
        elif "These posts are written" in prompt and "xếp" in prompt.lower():
            text = self.calendar
        else:
            text = "Đây là kết quả hoàn chỉnh của phòng, dùng được ngay sau khi chủ đọc lại."
        return RouterResult(content=text, model="gemini-3.5-flash-lite", provider="gemini", task="reason",
                            usage={"promptTokens": 1000, "completionTokens": 100})

    def complete_mode(self, *, messages, **kwargs):
        return self.complete(messages=messages, **kwargs)


class CompanyCostTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = CompanyStore(self.root)

    def run_company(self, router: FakeRouter, template: str = "online-shop-sales", cap: float | None = None, first=None):
        company = self.store.deploy_from_template(template)
        company_id = company["companyId"]
        if cap is not None:
            base = get_customization(self.root, company_id)["baseVersion"]
            save_draft(self.root, company_id, {"rules": {"monthlyBudgetUsd": cap}}, base_version=base)
            publish(self.root, company_id)
        if first:
            first(company_id)
        objective = self.store.add_objective(company_id, title="Bán thêm áo thun trong tháng này")
        tasks = TaskStore(self.root)
        task_ids = [tasks.create(title=f"{d['name']}: việc")["taskId"] for d in company["departments"]]
        delegation = self.store.record_delegation(
            company_id, objective_id=objective["objectiveId"], task_ids=task_ids, workforce_run_id=None)
        run_job(self.root, {"kind": "company", "companyId": company_id, "delegationId": delegation["delegationId"],
                            "objective": objective, "taskIds": task_ids}, router=router)
        return company_id, self.store.get(company_id)["delegations"][0], task_ids

    def test_every_model_call_of_a_run_is_in_the_ledger(self) -> None:
        router = FakeRouter()
        company_id, done, _ = self.run_company(router)
        self.assertEqual(done["status"], "completed", done["blockedReason"])
        rows = CostLedger(self.root).list_entries(limit=500)
        self.assertEqual(len(rows), len(router.prompts))
        self.assertEqual(len(rows), 14)  # plan, 6 departments, 6 grades, review
        self.assertEqual({row["companyId"] for row in rows}, {company_id})
        self.assertEqual(sum(row.get("department") == "Quảng cáo" for row in rows), 2)
        self.assertEqual(sum("department" not in row for row in rows), 2)
        self.assertAlmostEqual(self.store.snapshot(company_id)["costs"]["monthUsd"], 14 * (0.0003 + 0.00025), places=6)

    def test_left_out_departments_are_not_asked(self) -> None:
        router = FakeRouter(skip={"Quảng cáo": "Chưa muốn chi tiền", "khach cu": "Chưa có khách cũ"})
        company_id, done, task_ids = self.run_company(router)
        self.assertEqual(done["status"], "completed", done["blockedReason"])
        self.assertEqual(len(router.prompts), 10)
        left_out = {row["title"]: row["answer"] for row in done["outputs"] if row.get("skipped")}
        self.assertEqual(left_out, {"Quảng cáo": "Chưa muốn chi tiền", "Khách cũ": "Chưa có khách cũ"})
        self.assertEqual(sum(TaskStore(self.root).get(task_id) is not None for task_id in task_ids), 4)
        self.assertEqual(self.store.snapshot(company_id)["openTaskCount"], 0)

    def test_a_spent_cap_stops_the_run_before_any_call(self) -> None:
        def spend(company_id: str) -> None:
            CostLedger(self.root).record(provider="gemini", completion_tokens=1_000_000, model="gemini-3.5-flash-lite",
                                         company_id=company_id)

        router = FakeRouter()
        _, done, _ = self.run_company(router, cap=1.0, first=spend)
        self.assertEqual(router.prompts, [])
        self.assertEqual((done["status"], done["blockedReason"]), ("blocked", BUDGET_REASON))

    def test_the_cap_stops_a_run_in_the_middle(self) -> None:
        router = FakeRouter()
        _, done, _ = self.run_company(router, cap=0.0025)
        self.assertEqual(done["status"], "blocked")
        self.assertEqual(len(router.prompts), 5)
        self.assertTrue(done["outputs"][1]["answer"])
        self.assertEqual(done["outputs"][-1]["blockedReason"], BUDGET_REASON)

    def test_month_spend_counts_this_month_and_leaves_out_other_companies(self) -> None:
        ledger = CostLedger(self.root)
        rows = [
            {"ts": "2026-11-30T23:00:00Z", "estimatedUsd": 5},
            {"ts": "2026-12-01T00:00:00Z", "estimatedUsd": 1, "actualUsd": 0.5},
            {"ts": "2026-12-02T00:00:00Z", "estimatedUsd": 2, "companyId": "co_a"},
            {"ts": "2026-12-03T00:00:00Z", "estimatedUsd": 4, "companyId": "co_b"},
        ] + [{"ts": "2026-12-04T00:00:00Z", "estimatedUsd": 0.01}] * 600
        ledger.path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        self.assertEqual(ledger.month_spent(month="2026-12"), 12.5)
        self.assertEqual(ledger.month_spent(month="2026-12", company_id="co_a"), 8.5)

    def test_model_price_wins_over_provider_price(self) -> None:
        self.assertEqual(estimate_usd("gemini", 1_000_000, 1_000_000, "gemini-3.5-flash-lite"), 2.8)
        self.assertEqual(estimate_usd("openrouter", 1_000_000, 1_000_000, "openai/gpt-oss-20b:free"), 0.0)
        self.assertEqual(estimate_usd("gemini", 1_000_000, 0), 0.10)

    def test_streams_are_counted_and_settings_reach_the_real_router(self) -> None:
        def stream(*, messages, sink=None):
            yield "xin "
            yield "chào"
            sink["usage"] = {"promptTokens": 7, "completionTokens": 3}
            sink["model"] = "m"

        inner = SimpleNamespace(provider="gemini", stream_complete=stream)
        metered = MeteredRouter(inner, self.root, kind="job")
        metered.fallback_providers = ["openrouter"]
        self.assertEqual(inner.fallback_providers, ["openrouter"])
        self.assertEqual("".join(metered.stream_complete(messages=[])), "xin chào")
        row = CostLedger(self.root).list_entries()[0]
        self.assertEqual((row["kind"], row["model"], row["promptTokens"], row["completionTokens"]), ("job", "m", 7, 3))
        self.assertFalse(hasattr(metered, "complete_mode"))


class PlanTest(unittest.TestCase):
    DEPARTMENTS = [{"key": "a", "name": "Nội dung"}, {"key": "b", "name": "Quảng cáo"}]

    def test_checks_win_over_a_skip_and_not_everything_can_be_skipped(self) -> None:
        both = '```json\n{"criteria":{"Nội dung":["Có 3 bài"]},"skip":{"Nội dung":"x","Quảng cáo":"y"}}\n```'
        self.assertEqual(split_plan("Kế hoạch\n" + both, self.DEPARTMENTS),
                         ("Kế hoạch", {"Nội dung": ["Có 3 bài"]}, {"Quảng cáo": "y"}))
        every = '```json\n{"skip":{"Nội dung":"x","Quảng cáo":"y"}}\n```'
        self.assertEqual(split_plan(every, self.DEPARTMENTS)[2], {})
        self.assertEqual(split_plan("Không có JSON", self.DEPARTMENTS), ("Không có JSON", {}, {}))


    def test_a_broken_block_is_repaired_or_hidden(self) -> None:
        short = '```json\n{"criteria":{"Nội dung":["Có 3 bài"]}\n```'
        self.assertEqual(split_plan("Kế hoạch\n" + short, self.DEPARTMENTS), ("Kế hoạch", {"Nội dung": ["Có 3 bài"]}, {}))
        self.assertEqual(split_plan('Kế hoạch\n```json\n{"criteria": oops}\n```', self.DEPARTMENTS), ("Kế hoạch", {}, {}))


class MadeUpClaimTest(unittest.TestCase):
    def test_a_false_i_used_it_is_caught(self) -> None:
        def made_up(answer: str, facts: str = "") -> bool:
            return made_up_experience({"goal": "Tăng hoa hồng", "answer": answer, "facts": facts})

        self.assertTrue(made_up("Mình dùng thực tế thấy em tai nghe này kết nối nhanh"))
        self.assertTrue(made_up("Mình đã xài thử rồi nhé"))
        self.assertFalse(made_up("Mình đã dùng thử 2 tuần", facts="đặc điểm chủ ghi: mình đã dùng thử 2 tuần"))
        self.assertFalse(made_up("[chủ điền trải nghiệm thật]. Bài có link tiếp thị, mình nhận hoa hồng khi bạn mua."))
        self.assertFalse(made_up("Không viết 'mình đã dùng thử' khi chưa dùng"))

    def test_the_grader_sees_the_facts_for_content_only(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = CompanyStore(root)
            company = store.deploy_from_template("affiliate-sales")
            objective = store.add_objective(company["companyId"], title="Tăng hoa hồng")
            tasks = TaskStore(root)
            ids = [tasks.create(title=d["name"])["taskId"] for d in company["departments"]]
            run = store.record_delegation(company["companyId"], objective_id=objective["objectiveId"], task_ids=ids, workforce_run_id=None)
            router = FakeRouter()
            run_job(root, {"kind": "company", "companyId": company["companyId"], "delegationId": run["delegationId"],
                           "objective": objective, "taskIds": ids,
                           "files": [{"name": "marketing-facts:A", "text": "Tai nghe X1 pin 6 giờ"}]}, router=router)
            grades = [p for p in router.prompts if "You check another agent's work" in p]
            self.assertEqual([("pin 6 giờ" in p, "[chủ điền]" in p) for p in grades],
                             [(False, False), (False, False), (True, True), (False, False)])


class OnlineSalesTemplateTest(unittest.TestCase):
    def test_both_templates_deploy_with_their_own_roles(self) -> None:
        rows = {row["templateId"]: row for row in list_company_templates()}
        for template_id, count in (("online-shop-sales", 6), ("affiliate-sales", 4)):
            template = rows[template_id]
            self.assertTrue(template["deployable"])
            self.assertEqual(len(template["departments"]), count)
            for role_id in [template["ceoRoleTemplateId"], *(d["headRoleTemplateId"] for d in template["departments"])]:
                self.assertIsNotNone(get_template(role_id), role_id)

    def test_company_roles_stay_out_of_other_workspaces(self) -> None:
        names = {row["name"] for row in ONLINE_SALES_ROLES}
        self.assertFalse(names & {row["name"] for row in list_templates()})
        with tempfile.TemporaryDirectory() as temp:
            ensure_all_templates(temp)
            from uap.agent_skills import SkillStore

            self.assertFalse(names & {row["name"] for row in SkillStore(temp).list_skills()})

    def test_the_method_and_the_link_disclosure_reach_the_skill(self) -> None:
        from uap.agent_templates import template_skill_body

        body = template_skill_body(get_template("affiliate-content-writer"))
        self.assertIn("## How to work\n1. ", body)
        self.assertIn("Bài có link tiếp thị", body)

    def test_a_typed_department_gets_a_fitting_role(self) -> None:
        for name, role in {
            "Chăm sóc khách": "customer-support", "Tài chính": "financial-analyst", "Phòng Nội dung": "content-strategist",
            "Quảng cáo Facebook": "shop-ads-planner", "Bán hàng": "shop-closing", "Sales": "sales-development",
            "Số liệu bán hàng": "shop-sales-analyst", "Lễ tân đặt lịch": "operations-manager",
            "Tiếp thị liên kết": "affiliate-content-writer", "Marketing": "marketing-manager",
        }.items():
            self.assertEqual(role_for_department(name), role, name)
            self.assertIsNotNone(get_template(role))


if __name__ == "__main__":
    unittest.main()
