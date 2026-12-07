# 故障诊断台

本地分类模型根据设备运行参数和历史检修记录判断故障类型，展示判断依据并将低置信度预测交给人工研判。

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
| 设备台账 | `device` | 设备 | 设备编号、设备名称、设备类型 |
| 运行参数 | `parameter` | 参数 | 参数编号、参数名称、当前数值 |
| 诊断模型 | `model` | 模型 | 模型版本、训练日期、准确率值 |
| 诊断预测 | `prediction` | 预测 | 预测编号、设备编号、预测故障、置信度值、分类依据 |
| 人工研判 | `review` | 研判 | 研判编号、原预测项、研判意见 |
| 差异复核单 | `diff_review` | 差异复核单 | 复核单号、设备编号、预测A/B编号、送审号、核对依据、签字结论 |
| 维修记录 | `repair_log` | 维修记录 | 记录编号、故障类型、报修时间 |
| 传感器校准 | `sensor` | 传感器 | 传感器编号、安装位置、校准日期 |
| 趋势分析 | `trend` | 趋势 | 趋势编号、参数编号、变化方向 |
| 振动监测 | `vibration` | 振动 | 监测编号、振动频率、振幅数值 |
| 温度热像 | `thermal` | 温度 | 热像编号、最高温度、异常区域 |
| 润滑油分析 | `lubrication` | 润滑油 | 油样编号、采样日期、粘度数值 |
| 部件关联 | `component` | 部件 | 部件编号、部件名称、适用设备 |
| 训练样本 | `training` | 样本 | 样本编号、故障现象、标注类型 |
| 纠错记录 | `feedback` | 纠错 | 纠错编号、错误预测、正确故障 |
| 停机记录 | `downtime` | 停机 | 停机编号、设备编号、停机时长 |
| 诊断规则 | `rule` | 规则 | 规则编号、规则条件、故障类型 |
| 告警策略 | `alarm` | 告警 | 策略编号、告警级别、通知方式 |
| 检修计划 | `plan` | 计划 | 计划编号、设备编号、计划日期 |
| 可靠性指标 | `mtbf` | 可靠性 | 指标编号、MTBF值、MTTR值 |
| 诊断审计 | `audit` | 审计 | 审计编号、诊断时间、模型版本 |

## 差异复核单流程（同设备两笔预测对照）

诊断预测页提供「两笔预测对照核对（差异复核入口）」（路由 `/prediction/compare`）：
运维员选择同一台设备的两笔预测，并排核对置信度与分类依据的共同项/独有项，
勾选确认「那一对分类依据」后生成差异复核单（模块 `diff_review`，导航「差异复核单」，路由 `/diff_review`）。

领域不变量（均在 `app/services/diff_review.py` 与 `app/services/prediction.py` 内强制）：

- 差异单只能关联**同一台设备**的两笔预测，跨设备建单/对照直接拒绝。
- 运维员核对的依据冻结为核对快照；送审包与工程师签字都绑定该快照。
  之后预测被「重新推断」更正依据（例如 P18 由「绝缘」更正为「润滑不良」），
  刷新或按原送审号重投都不会把未核对的新依据带入该次签字；
  签字引用必须命中核对对且同时覆盖两笔预测。
- 送审生成唯一送审号并由模拟受理通道即时给出「送审受理答复」；
  通道可通过 `POST /api/diff_review/gateway/disconnect|connect` 断开/恢复。
  断开后按原送审号重试是幂等的，一笔送审只留下一个可继续办理的结果。
- 工程师在差异单上「领取」后签字，结论与当时两笔材料快照一并归档，
  可经 `GET /api/diff_review/tickets/{id}` 回查，并同步生成 `review` 模块的 `REVI-D<单号>` 研判记录。

专用接口（通用资源路由 `/api/{module}` 仍保留列表/详情/登记/动作）：

```text
GET  /api/diff_review/options                 # 设备清单与预测材料摘要
GET  /api/diff_review/compare?a=P17&b=P18      # 两笔预测对照（置信度/依据差异）
POST /api/diff_review/tickets                  # 建单（可同时带 checked_basis 完成核对）
GET  /api/diff_review/tickets/{id}             # 单据 + 原送审号办理核查
POST /api/diff_review/tickets/{id}/check       # 运维员核对/重新核对
POST /api/diff_review/tickets/{id}/submit      # 发起送审（可带 submission_no 幂等重试）
POST /api/diff_review/tickets/{id}/retry       # 按原送审号重试
POST /api/diff_review/tickets/{id}/claim      # 工程师领取
POST /api/diff_review/tickets/{id}/sign       # 签字（conclusion + citations）
GET  /api/diff_review/tickets/{id}/handlability
GET/POST /api/diff_review/gateway              # 受理答复通道状态/控制
POST /api/prediction/reinfer-code/{code}       # 触发某笔预测重新推断（可带新分类依据）
```

端到端场景核验脚本：`python3 scripts/verify_diff_flow.py http://127.0.0.1:8000`
（覆盖 P17/P18、置信度 1/0.5、绝缘独有、润滑不良更正、断链幂等、签字绑定与回查的 71 项断言）；
服务层回归测试：`backend/tests/test_diff_review.py`。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
