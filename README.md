# 非遗文化传承保护平台

非遗传承人、保护单位和专家协作管理非遗项目申报、传承人认定、技艺记录、文化活动组织和濒危等级评估，确保每项非遗技艺得到系统性记录与活态传承。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 非遗项目 | `heritage_item` | 项目档案 | 项目名称、所属类别、申报地区 |
| 传承人名录 | `inheritor` | 传承人 | 姓名、代表技艺、传承谱系 |
| 技艺实录 | `skill_record` | 记录影像 | 关联项目、记录日期、记录形式 |
| 传习所 | `workshop` | 传习场所 | 场所名称、依托单位、学员容量 |
| 授徒记录 | `training` | 授徒台账 | 师傅姓名、徒弟姓名、传授技艺 |
| 展演活动 | `exhibition` | 活动方案 | 活动名称、展演形式、举办时间 |
| 田野调查 | `survey` | 调查报告 | 调查地点、调查对象、发现内容 |
| 濒危评估 | `endangerment` | 评估档案 | 评估项目、濒危等级、评估依据 |
| 专项经费 | `funding` | 经费拨付 | 拨款项目、拨付金额、用途说明 |
| 专家评审 | `audit` | 评审意见 | 评审项目、评审专家、评审结论 |
| 文献档案 | `documentation` | 文献条目 | 文献标题、文献类型、索引编号 |
| 修复保护 | `restoration` | 修复记录 | 修复对象、病害描述、修复方案 |
| 文创开发 | `product_dev` | 产品档案 | 产品名称、融入技艺、设计稿号 |
| 民俗节庆 | `festival` | 节庆安排 | 节庆名称、举办地点、时间安排 |
| 数字档案 | `digital_archive` | 数字化 | 源文件、格式转换、分辨率 |
| 合作交流 | `cooperation` | 合作协议 | 合作方、合作内容、签署日期 |
| 知识产权 | `rights` | 产权登记 | 权利类型、登记号、权利人 |
| 年度报告 | `annual_report` | 年报档案 | 报告年度、完成事项、资金使用 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 项目生效凭据、录入回执与打样许可

非遗项目的“确认生效”按**同一次项目生效凭据**管理，修复“项目撤回后旧页面重放
`录入项目` 把档案复活为已确认”的问题：

- 每次 `录入项目` / `重新办理确认` 生效时，在项目档案上签发凭据世代
  （`生效凭据号`，形如 `YXJ-HERI-0004-G1`）并追加一条不可变的**录入回执**
  （`回执记录`，回执号形如 `HZSL-...`）。
- `撤回记录` 后当前凭据立即置为 `已失效`。此后旧页面重放 `录入项目`
  （无论是否携带旧凭据）都会被识别为同一次凭据的重复/过期操作并返回
  `ok:false`，项目保持 `已撤回`，拦截动作也写入回执台账；原录入回执仍可查询。
- 已确认状态下重复 `录入项目` 是同一有效凭据的幂等重复提交，不重复签发。
- 恢复保护名录只能走 `重新办理确认`（或重新登记新申报后确认），签发新世代
  凭据；重复 `撤回记录`、打开旧项目页都不构成授权。
- 文创开发登记产品时填写 `项目生效凭据`，后端 `ProductDevService` 强制校验：
  凭据不存在/已失效/与项目不一致一律拒绝；不带凭据的旧页面重放草稿只能落为
  草稿（`凭据校验状态=未提供`），不得借用任何打样用量。
- 打样许可台账（store key `proofing_permit`，服务
  `app/services/proofing_permit.py`，不计入 18 个模块）独立于项目凭据：
  批准时校验凭据有效；项目撤回**不会**自动终止许可。经办人须在原单登记
  `登记撤回处理`（实物是否已经试产、处理结果 `继续履行/待补审/终止`、备注）。
  `启动试产` 只消费许可自身“核准件数 − 已用件数”的真实余量（标准场景为
  只限一件、原样件未启动）；`待补审` 时拒绝打样，`补审通过` 后恢复；
  旧页重放产品草稿没有消费许可用量的路径。

接口与页面：

- `GET /api/project-flow/projects/{id}/order`（别名
  `GET /api/heritage_item/{id}/order`、`/api/business/project-order/{id}`）：
  经办人原单视图，聚合凭据、回执、待处理引用（至少两份）、打样许可，并给出
  `verdict = 可试产 | 待补审 | 不可试产 | 无打样许可`。
- `GET /api/heritage_item/{id}/receipts`、`GET /api/project-flow/receipts/{receipt_no}`：回执查询。
- `GET /api/project-flow/credentials/verify?credential_no=...`：凭据校验。
- `GET/POST /api/project-flow/proofing-permits`、
  `POST /api/project-flow/proofing-permits/{id}/actions`；
  同一台账也走通用契约 `GET/POST /api/proofing_permit` 与
  `POST /api/proofing_permit/{id}/actions`（动作字段可放 `values` 或顶层）。
- `POST /api/project-flow/scenario/bootstrap`：编排/复用题目标准场景。
- 前端：非遗项目行内 `原单工作台`（`/project-order/:projectId`），
  文创开发页 `打样许可台账`（`/proofing-permits`，侧边栏同名入口）。
- `backend/tests/test_project_flow.py` 覆盖上述完整场景（55 个后端测试全部通过）。

种子数据内置了题目叙述的标准事故现场（项目 id=4 `潮绣钉金绣技艺` 已撤回、
3 份待处理引用、旧页重放产品草稿 `PROD-REPLAY-001`、许可 `DY-DA-2026-0001`
核准 1 件且未消费、撤回处理为继续履行），首次启动即可在原单看到 `可试产`。

