"""题目叙述场景的回归测试：旧确认不得复活撤回项目、凭据识别重复/过期操作、
一件打样许可与旧录入残留资格分离、原单可判定可试产/待补审。"""
from __future__ import annotations

import os
import tempfile

import pytest

os.environ["WORKBENCH_DB"] = ":memory:"


@pytest.fixture(autouse=True)
def reset_store():
    """每个测试前重置数据库（与 test_services 相同的隔离方式）。"""
    from app.store import store

    tmp = tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False)
    tmp.close()
    os.environ["WORKBENCH_DB"] = tmp.name
    store.path = type(store.path)(tmp.name)
    store.__init__()
    yield
    if os.path.exists(tmp.name):
        os.unlink(tmp.name)


@pytest.fixture
def client(reset_store):
    from fastapi.testclient import TestClient
    from app.main import app

    return TestClient(app)


def _create_confirmed_project(svc=None, name: str = "苏绣·凭据测试"):
    from app.services.heritage_item import HeritageItemService

    svc = svc or HeritageItemService()
    entry, missing = svc.create_entry(
        {"项目名称": name, "所属类别": "传统美术", "申报地区": "江苏省",
         "保护单位": "苏州刺绣研究所", "登记编号": f"HERI-T-{abs(hash(name)) % 10000:04d}",
         "负责人": "张工"}
    )
    assert entry is not None, missing
    result, msg = svc.run_action(entry["id"], "录入项目")
    assert result is not None, msg
    return svc, result


# ---- 凭据与回执 ----

def test_confirm_issues_credential_and_receipt():
    from app.services.heritage_item import HeritageItemService
    from app import flow

    svc = HeritageItemService()
    _, project = _create_confirmed_project(svc, "凭据签发项目")
    assert project["status"] == "已确认"
    cred_no = project["生效凭据号"]
    assert cred_no.startswith("YXJ-") and cred_no.endswith("-G1")
    assert project["凭据状态"] == "有效"
    assert len(project["凭据记录"]) == 1 and project["凭据记录"][0]["status"] == "有效"
    receipt_no = project["回执记录"][0]["receipt_no"]
    assert receipt_no.startswith("HZSL-")

    found = flow.find_receipt(receipt_no)
    assert found is not None and found["project_name"] == "凭据签发项目"

    verdict = flow.verify_credential(cred_no)
    assert verdict["valid"] is True and verdict["code"] == "OK"


def test_original_receipt_still_queryable_after_withdraw_and_replay_blocked(client):
    """撤回后旧页面重放录入被拦截，项目保持已撤回，原回执仍可查。"""
    from app.services.heritage_item import HeritageItemService

    svc = HeritageItemService()
    _, project = _create_confirmed_project(svc, "回执可查项目")
    pid = project["id"]
    cred_no = project["生效凭据号"]
    receipt_no = project["回执记录"][0]["receipt_no"]

    result, msg = svc.run_action(pid, "撤回记录")
    assert result is not None and result["status"] == "已撤回"

    # 服务层直接重放旧确认（不带凭据也必须拦截）
    replay, msg = svc.run_action(pid, "录入项目")
    assert replay is None
    assert "已撤回" in msg and "凭据" in msg and "重新办理确认" in msg

    again = svc.get_entry(pid)
    assert again["status"] == "已撤回"
    assert again["凭据状态"] == "已失效"
    assert again["凭据记录"][0]["status"] == "已失效"

    # 拦截留痕
    assert any(r["result"] == "rejected_expired" for r in again["回执记录"])

    # HTTP 旧页面重放（携带旧凭据）
    resp = client.post(f"/api/heritage_item/{pid}/actions",
                       json={"action": "录入项目", "credential": cred_no})
    data = resp.json()
    assert data["ok"] is False
    assert "失效" in data["message"] and "重新办理确认" in data["message"]
    assert client.get(f"/api/heritage_item/{pid}").json()["status"] == "已撤回"

    # 原录入回执仍可查
    r = client.get(f"/api/project-flow/receipts/{receipt_no}")
    assert r.status_code == 200
    assert r.json()["receipt"]["action"] == "录入项目"
    # 回执列表接口
    r = client.get(f"/api/project-flow/projects/{pid}/receipts")
    kinds = {x["kind"] for x in r.json()["receipts"]}
    assert "项目录入确认" in kinds and "旧操作重放拦截" in kinds


def test_duplicate_confirm_while_active_is_idempotent():
    from app.services.heritage_item import HeritageItemService

    svc = HeritageItemService()
    _, project = _create_confirmed_project(svc, "重复确认项目")
    pid = project["id"]
    cred_no = project["生效凭据号"]

    # 通过请求上下文模拟旧页面携带同一有效凭据的重复提交
    from app import flow
    with flow.request_context({"credential": cred_no}):
        entry, message = svc.run_action(pid, "录入项目")
    assert entry is not None and entry["status"] == "已确认"
    assert "重复" in message
    fresh = svc.get_entry(pid)
    assert len(fresh["凭据记录"]) == 1  # 没有重复签发世代


def test_reconfirm_after_withdraw_issues_new_generation():
    from app.services.heritage_item import HeritageItemService
    from app import flow

    svc = HeritageItemService()
    _, project = _create_confirmed_project(svc, "重新确认项目")
    pid = project["id"]
    old_cred = project["生效凭据号"]
    svc.run_action(pid, "撤回记录")

    # 旧凭据重放仍被拦截
    blocked, _ = svc.run_action(pid, "录入项目")
    assert blocked is None

    # 合法恢复：重新办理确认 -> 新世代凭据
    entry, msg = svc.run_action(pid, "重新办理确认")
    assert entry is not None and entry["status"] == "已确认", msg
    new_cred = entry["生效凭据号"]
    assert new_cred != old_cred and new_cred.endswith("-G2")
    assert entry["凭据状态"] == "有效"
    gens = {c["generation"]: c["status"] for c in entry["凭据记录"]}
    assert gens[1] == "已失效" and gens[2] == "有效"

    verdict = flow.verify_credential(new_cred)
    assert verdict["valid"] is True
    stale = flow.verify_credential(old_cred)
    assert stale["valid"] is False and stale["code"] == "CREDENTIAL_REVOKED"

    # 携带旧世代凭据对已确认项目重复提交 -> 判过期
    with flow.request_context({"credential": old_cred}):
        entry2, msg2 = svc.run_action(pid, "录入项目")
    assert entry2 is None and "过期" in msg2

    # 另一条合法路径：撤回后 提交确认 -> 录入项目，同样签发新凭据
    svc.run_action(pid, "撤回记录")
    svc.run_action(pid, "提交确认")
    entry3, msg3 = svc.run_action(pid, "录入项目")
    assert entry3 is not None and entry3["status"] == "已确认", msg3
    assert entry3["生效凭据号"].endswith("-G3")


def test_repeated_withdrawal_does_not_grant_anything():
    from app.services.heritage_item import HeritageItemService

    svc = HeritageItemService()
    _, project = _create_confirmed_project(svc, "重复撤回项目")
    pid = project["id"]
    svc.run_action(pid, "撤回记录")
    entry, msg = svc.run_action(pid, "撤回记录")
    assert entry["status"] == "已撤回"
    assert "重复撤回" in msg
    assert any(r["kind"] == "重复撤回" for r in entry["回执记录"])
    # 重复撤回后旧录入依然不能复活
    replay, _ = svc.run_action(pid, "录入项目")
    assert replay is None


# ---- 文创产品登记凭据校验 ----

def test_product_registration_credential_validation(client):
    from app.services.heritage_item import HeritageItemService
    from app.services.product_dev import ProductDevService

    hsvc = HeritageItemService()
    _, project = _create_confirmed_project(hsvc, "文创凭据项目")
    pid = project["id"]
    cred = project["生效凭据号"]
    psvc = ProductDevService()

    # 有效凭据 -> 登记成功并绑定
    product, missing = psvc.create_entry({
        "产品名称": "凭据丝巾", "融入技艺": "文创凭据项目",
        "设计稿号": "DES-CRED-1", "项目生效凭据": cred,
    })
    assert product is not None, missing
    assert product["凭据校验状态"] == "有效"
    assert product["项目档案ID"] == pid

    # 凭据与项目不一致 -> 拒绝
    _, other = _create_confirmed_project(HeritageItemService(), "另一个项目")
    bad, errs = psvc.create_entry({
        "产品名称": "错配产品", "融入技艺": "文创凭据项目",
        "设计稿号": "DES-CRED-2", "项目生效凭据": other["生效凭据号"],
    })
    assert bad is None and "不一致" in errs[0]

    # 不存在的凭据 -> HTTP 拒绝
    resp = client.post("/api/product_dev", json={"values": {
        "产品名称": "假凭据产品", "融入技艺": "文创凭据项目",
        "设计稿号": "DES-CRED-3", "项目生效凭据": "YXJ-NOPE-G9"}})
    assert resp.json()["ok"] is False and "不存在" in resp.json()["message"]

    # 撤回后用旧凭据登记 -> 拒绝
    hsvc.run_action(pid, "撤回记录")
    resp = client.post("/api/product_dev", json={"values": {
        "产品名称": "旧凭据产品", "融入技艺": "文创凭据项目",
        "设计稿号": "DES-CRED-4", "项目生效凭据": cred}})
    data = resp.json()
    assert data["ok"] is False and "失效" in data["message"]

    # 不带凭据的旧页面重放草稿仍可落为草稿，但标记未校验
    draft, _ = psvc.create_entry({
        "产品名称": "旧页重放草稿", "融入技艺": "文创凭据项目",
        "设计稿号": "DES-REPLAY-X", "引用来源": "旧页面重放",
    })
    assert draft is not None and draft["status"] == "草稿"
    assert draft["凭据校验状态"] == "未提供"


# ---- 标准种子场景：至少两份待处理引用 + 一件许可 ----

def test_seeded_canonical_scenario_invariants(client):
    order = client.get("/api/project-flow/projects/4/order").json()
    assert order["project"]["项目名称"] == "潮绣钉金绣技艺"
    assert order["summary"]["withdrawn"] is True
    assert order["summary"]["pending_references"] >= 2

    refs = order["references"]
    pending = [r for r in refs if r["pending"]]
    assert len(pending) >= 2
    replay_drafts = [r for r in refs if r["is_old_page_replay"]]
    assert len(replay_drafts) == 1
    draft = replay_drafts[0]
    assert draft["module"] == "product_dev" and draft["status"] == "草稿"
    assert draft["borrow_allowed"] is False
    assert draft["qualification_usable"] is False

    permits = order["proofing_permits"]
    assert len(permits) == 1
    permit = permits[0]
    assert permit["限额件数"] == 1
    assert permit["已用件数"] == 0
    assert permit["剩余件数"] == 1
    assert permit["实物试产状态"] == "未启动"
    assert permit["许可用途"].strip()
    assert permit["撤回处理结果"] == "继续履行"
    assert order["verdict"] == "可试产"
    assert permit["trial"]["verdict"] == "可试产"

    # 凭据已失效，但许可本身是真实获批资格
    assert order["credentials"][0]["status"] == "已失效"
    v = client.get("/api/project-flow/credentials/verify",
                    params={"credential_no": "YXJ-HERI-CX-2026-007-G1"}).json()
    assert v["valid"] is False


def test_seeded_permit_single_quota_consumed_only_once(client):
    # 原单显示可试产
    order = client.get("/api/project-flow/projects/4/order").json()
    assert order["verdict"] == "可试产"

    resp = client.post("/api/project-flow/proofing-permits/1/actions",
                       json={"action": "启动试产", "operator": "经办人"})
    assert resp.json()["ok"] is True
    assert "1/1" in resp.json()["message"]

    # 唯一一件用量已消费，第二次必须拒绝；旧草稿没有任何借用路径
    resp2 = client.post("/api/project-flow/proofing-permits/1/actions",
                         json={"action": "启动试产"})
    assert resp2.json()["ok"] is False and "用量" in resp2.json()["message"]

    order = client.get("/api/project-flow/projects/4/order").json()
    permit = order["proofing_permits"][0]
    assert permit["已用件数"] == 1 and permit["剩余件数"] == 0
    assert order["verdict"] == "不可试产"

    # 产品草稿行没有被赋予任何用量
    draft = client.get("/api/product_dev/4").json()
    assert draft["凭据校验状态"] == "未提供"


# ---- 动态场景：撤回后未登记处理 -> 待补审；处理 -> 可试产 ----

def test_withdrawal_handling_lifecycle_and_quota_separation(client):
    from app.services.heritage_item import HeritageItemService
    from app.services.proofing_permit import ProofingPermitService
    from app.services.product_dev import ProductDevService

    hsvc = HeritageItemService()
    _, project = _create_confirmed_project(hsvc, "动态打样场景项目")
    pid = project["id"]
    cred = project["生效凭据号"]

    psvc = ProofingPermitService()
    permit, errs = psvc.create_entry({
        "项目档案ID": pid, "项目名称": "动态打样场景项目",
        "项目生效凭据": cred, "文创负责人": "林砚秋",
        "许可用途": "动态场景单件打样", "限额件数": 1,
    })
    assert permit is not None, errs
    permit_id = permit["id"]

    # 另有一份只来自旧页面重放的产品草稿（无凭据）
    prod = ProductDevService()
    draft, _ = prod.create_entry({
        "产品名称": "动态旧页草稿", "融入技艺": "动态打样场景项目",
        "设计稿号": "DES-DYN-REPLAY", "引用来源": "旧页面重放",
    })
    assert draft is not None

    # 撤回项目，且尚未登记撤回处理结果
    hsvc.run_action(pid, "撤回记录")
    order = client.get(f"/api/project-flow/projects/{pid}/order").json()
    assert order["verdict"] == "待补审"
    assert order["summary"]["pending_references"] >= 1

    # 待补审状态下启动打样被拒（真实许可也不能越过补审）
    resp = client.post(f"/api/project-flow/proofing-permits/{permit_id}/actions",
                       json={"action": "启动试产"})
    assert resp.json()["ok"] is False and "待补审" in resp.json()["message"]

    # 登记撤回处理：决定待补审 + 实物未启动
    resp = client.post(f"/api/project-flow/proofing-permits/{permit_id}/actions", json={
        "action": "登记撤回处理",
        "values": {"实物是否已经试产": "未启动", "处理结果": "待补审", "处理备注": "需补充撤回影响审查"},
    })
    assert resp.json()["ok"] is True
    order = client.get(f"/api/project-flow/projects/{pid}/order").json()
    assert order["verdict"] == "待补审"

    # 补审通过 -> 可试产
    resp = client.post(f"/api/project-flow/proofing-permits/{permit_id}/actions",
                       json={"action": "补审通过"})
    assert resp.json()["ok"] is True
    order = client.get(f"/api/project-flow/projects/{pid}/order").json()
    assert order["verdict"] == "可试产"

    # 消费唯一一件
    resp = client.post(f"/api/project-flow/proofing-permits/{permit_id}/actions",
                       json={"action": "启动试产"})
    assert resp.json()["ok"] is True
    assert resp.json()["entry"]["实物试产状态"] == "试产中"

    # 登记实物已完成试产
    resp = client.post(f"/api/project-flow/proofing-permits/{permit_id}/actions",
                       json={"action": "完成试产"})
    assert resp.json()["ok"] is True
    assert resp.json()["entry"]["实物试产状态"] == "已试产"


def test_terminate_decision_makes_permit_unusable(client):
    from app.services.heritage_item import HeritageItemService
    from app.services.proofing_permit import ProofingPermitService

    hsvc = HeritageItemService()
    _, project = _create_confirmed_project(hsvc, "终止许可场景项目")
    pid = project["id"]
    permit, _ = ProofingPermitService().create_entry({
        "项目档案ID": pid, "项目名称": "终止许可场景项目",
        "项目生效凭据": project["生效凭据号"], "许可用途": "终止路径打样", "限额件数": 2,
    })
    hsvc.run_action(pid, "撤回记录")

    resp = client.post(f"/api/project-flow/proofing-permits/{permit['id']}/actions", json={
        "action": "登记撤回处理",
        "values": {"实物是否已经试产": "未启动", "处理结果": "终止", "处理备注": "不再开发"},
    })
    assert resp.json()["ok"] is True
    assert resp.json()["entry"]["状态"] == "已终止"

    resp = client.post(f"/api/project-flow/proofing-permits/{permit['id']}/actions",
                       json={"action": "启动试产"})
    assert resp.json()["ok"] is False and "终止" in resp.json()["message"]


def test_permit_create_requires_valid_credential(client):
    # 无凭据不能批准许可
    resp = client.post("/api/project-flow/proofing-permits", json={"values": {
        "项目名称": "不存在项目", "许可用途": "x"}})
    assert resp.json()["ok"] is False

    from app.services.heritage_item import HeritageItemService
    _, project = _create_confirmed_project(HeritageItemService(), "许可凭据门槛项目")
    hsvc = HeritageItemService()
    hsvc.run_action(project["id"], "撤回记录")
    resp = client.post("/api/project-flow/proofing-permits", json={"values": {
        "项目档案ID": project["id"], "项目名称": "许可凭据门槛项目",
        "项目生效凭据": project["生效凭据号"], "许可用途": "撤回后批许可"}})
    assert resp.json()["ok"] is False and "失效" in resp.json()["message"]


# ---- 路由与工作台入口 ----

def test_project_flow_routes_and_generic_dispatch(client):
    r = client.get("/api/project-flow/proofing-permits")
    assert r.status_code == 200 and r.json()["total"] >= 1

    # proofing_permit 也走通用资源路由契约
    r = client.get("/api/proofing_permit")
    assert r.status_code == 200 and r.json()["total"] >= 1
    r = client.get("/api/proofing_permit/1")
    assert r.status_code == 200 and r.json()["许可编号"] == "DY-DA-2026-0001"

    # 业务路由别名
    r = client.get("/api/business/project-order/4")
    assert r.status_code == 200 and r.json()["verdict"] in {"可试产", "待补审", "不可试产"}
    r = client.get("/api/business/proofing-permits")
    assert r.status_code == 200

    # 不存在的原单 404
    assert client.get("/api/project-flow/projects/99999/order").status_code == 404
    assert client.get("/api/project-flow/receipts/NOPE").status_code == 404


def test_scenario_bootstrap_is_idempotent(client):
    r1 = client.post("/api/project-flow/scenario/bootstrap")
    assert r1.status_code == 200 and r1.json()["project"]["项目名称"] == "潮绣钉金绣技艺"
    r2 = client.post("/api/project-flow/scenario/bootstrap")
    assert r2.status_code == 200
    assert r2.json()["project_id"] == r1.json()["project_id"]


def test_overview_still_reports_all_modules(client):
    r = client.get("/api/overview")
    assert r.status_code == 200
    names = {m["name"] for m in r.json()["modules"]}
    assert "heritage_item" in names and "product_dev" in names and "proofing_permit" in names


def test_heritage_natural_path_aliases_and_credential_field(client):
    from app.services.heritage_item import HeritageItemService

    svc = HeritageItemService()
    _, project = _create_confirmed_project(svc, "自然路径别名项目")
    pid = project["id"]
    # 项目行同时暴露题目所用的“项目生效凭据”字段名
    assert project["项目生效凭据"] == project["生效凭据号"]

    r = client.get(f"/api/heritage_item/{pid}/receipts")
    assert r.status_code == 200
    assert any(x["kind"] == "项目录入确认" for x in r.json()["receipts"])

    r = client.get(f"/api/heritage_item/{pid}/order")
    assert r.status_code == 200
    assert r.json()["project_id"] == pid

    r = client.get(f"/api/heritage_item/{pid}/workbench")
    assert r.status_code == 200 and r.json()["project_id"] == pid

    assert client.get("/api/heritage_item/99999/order").status_code == 404
    assert client.get("/api/heritage_item/99999/receipts").status_code == 404


def test_action_payload_top_level_business_fields(client):
    """脚本把处理字段放在动作体顶层（而非 values 内）时也能被领域服务读取。"""
    # 种子许可 1 初始可试产；用通用资源动作路由 + 顶层中文字段登记撤回处理为待补审
    resp = client.post("/api/proofing_permit/1/actions", json={
        "action": "登记撤回处理",
        "实物是否已经试产": "未启动",
        "处理结果": "待补审",
        "处理备注": "顶层字段兼容性核验",
    })
    data = resp.json()
    assert data["ok"] is True, data["message"]
    assert data["entry"]["状态"] == "待补审"
    assert data["entry"]["撤回处理结果"] == "待补审"

    # 顶层字段创建许可也兼容（先准备一个有效凭据项目）
    from app.services.heritage_item import HeritageItemService
    _, project = _create_confirmed_project(HeritageItemService(), "顶层字段许可项目")
    resp = client.post("/api/project-flow/proofing-permits", json={
        "项目档案ID": project["id"],
        "项目名称": "顶层字段许可项目",
        "项目生效凭据": project["生效凭据号"],
        "许可用途": "顶层字段创建",
        "限额件数": "1",
    })
    assert resp.json()["ok"] is True, resp.json().get("message")
