# expense-approval-kit

报销审批工具包：报销单提交校验、多级审批流、部门预算预占与超支预警。零依赖，Python 3.11+，金额全程用整数分计算，不会出现浮点误差。

## 使用场景

- 小团队还在用表格和群聊跑报销：单子提交后谁审、审到哪一级、预算还剩多少，全靠人工对表。
- 财务每月手工汇总各部门报销额，月底才发现某个类别已经超支。
- 同一张发票被重复报销，靠肉眼很难发现。
- 审批人休假，单子卡住没人知道该转给谁。

这个工具包把这几件事做成可编程的规则：提交时校验金额、类别、发票号查重和附件必填；按金额阈值自动决定审批级数；提交即预占预算，通过后确认，驳回或撤回释放；随时按部门、类别、月份出统计和预算使用率预警。

## 安装

零依赖，不需要安装第三方包。直接克隆后用源码运行：

```bash
PYTHONPATH=src python3 examples/demo.py
```

也可以用 pip 安装（需要 setuptools）：

```bash
pip install .
expense-approval --help
```

## 真实示例

运行 `PYTHONPATH=src python3 examples/demo.py` 的真实输出如下（逐字复制自实际运行结果）：

```text
== Expenses ==
E001 approved sales/meals 320.50 levels=1 assignee=-
E002 approved sales/travel 4200.00 levels=2 assignee=-
E003 rejected ops/office 850.00 levels=2 assignee=-
E004 pending sales/travel 3900.00 levels=2 assignee=manager
== Budgets ==
ops/office/2026-12 limit=1000.00 reserved=0.00 confirmed=0.00 remaining=1000.00
sales/meals/2026-12 limit=2000.00 reserved=0.00 confirmed=320.50 remaining=1679.50
sales/travel/2026-12 limit=10000.00 reserved=3900.00 confirmed=4200.00 remaining=1900.00
== Warnings ==
warning sales/travel/2026-12 used=8100.00 utilization=81%
== Stats by department ==
ops approved=0.00 pending=0.00 rejected=850.00
sales approved=4520.50 pending=3900.00 rejected=0.00
== Audit for E002 ==
#3 submit by bob draft->pending level=1
#4 approve by manager pending->pending level=2
#5 approve by director pending->approved level=2
```

示例里四张单分别走了单级通过、两级通过、驳回释放预算、待审预占预算四条路径；sales/travel 预算使用率达到 81%，触发预警。

## 核心规则

- 金额：用整数分存储，入口接受字符串、整数或 Decimal，拒绝 float 和超过两位小数的金额；金额必须为正。
- 类别：默认 travel、meals、office、transport、lodging、training、other，可在 ApprovalConfig 里改。
- 发票查重：同一发票号在草稿、待审、已通过状态下不允许重复；驳回或撤回后释放，可修正重提。
- 附件规则：默认 travel、lodging 类别必须带附件，金额达到 1000 元也必须带附件；两条规则都可配置或关闭。
- 审批级数：默认 500 元以内 1 级、5000 元以内 2 级、超过 5000 元 3 级，阈值可配置。
- 状态机：草稿、待审、已通过、已驳回、已撤回；驳回必须写理由，转交不改变当前级数，提交人不能审自己的单，非法流转直接拒绝且状态不变；每一步都写入审计日志。
- 预算：按部门、类别、月份设置月度预算；提交时预占，通过后转为确认，驳回或撤回释放；预占会超限时提交失败、单子留在草稿；没有配置预算的组合允许提交，只做统计不做拦截。
- 预警：预算使用率（预占加确认）达到阈值（默认 80%）报 warning，超过 100% 报 exceeded。

## 命令行

```bash
PYTHONPATH=src python3 -m expense_approval.cli --db expenses.json set-budget sales meals 2026-12 1000.00
PYTHONPATH=src python3 -m expense_approval.cli --db expenses.json create E1 --submitter alice --department sales --category meals --amount 120.00 --date 2026-12-02 --description lunch --invoice INV-1
PYTHONPATH=src python3 -m expense_approval.cli --db expenses.json submit E1 --actor alice
PYTHONPATH=src python3 -m expense_approval.cli --db expenses.json approve E1 --actor manager
PYTHONPATH=src python3 -m expense_approval.cli --db expenses.json stats
PYTHONPATH=src python3 -m expense_approval.cli --db expenses.json warnings
```

数据保存在一个 JSON 文件里，默认审批人是 1 级 manager、2 级 director、3 级 finance。

## 限制

- 这是流程与统计工具，不替代财务制度本身：审批权限、报销标准、税务合规仍由公司制度决定，工具只按你配置的规则执行。
- 没有用户账号、登录和权限系统，actor 只是字符串标识，接入真实系统时要自己做身份认证。
- 附件只记录文件名或路径，不校验文件真实性，也不做发票真伪查验和 OCR 识别。
- 预算只做部门加类别加月份一层，没有项目、成本中心等多维预算，也没有跨月结转。
- 存储是单机 JSON 文件，不适合多人并发写入；规模变大时建议换数据库实现 Store 接口。
- 不处理付款、打款和记账凭证生成，只管审批流和预算占用。

## 变现对接

这个工具包适合作为财务自动化服务的可复用底座，具体可落地的服务包括：

- 报销流程自动化搭建：把客户现有的报销制度（金额阈值、审批人、附件要求）配置进 ApprovalConfig 和审批人表，交付一套能跑的提交加审批加预算预占流程，替换表格加群聊的人工流转。
- 预算预警月报：每月按部门、类别汇总已确认和预占金额，输出使用率预警清单，让财务在超支前干预，而不是月底对账才发现。
- 审批效率分析：基于审计日志统计每级审批耗时、驳回率和转交次数，定位卡单环节，给管理层出审批效率报告。
- 发票查重专项：批量导入历史报销单做发票号查重，输出重复报销风险清单。
- 系统集成开发：在此底座上对接企业微信、飞书、钉钉的审批回调，或对接财务软件的凭证接口，把通过的报销单自动推送到记账环节。

工具本身只做流程与统计，不替代财务制度本身；制度设计、税务合规判断仍需客户财务负责人确认。

## 路线图

- 审批超时提醒和自动转交规则（按天数配置）。
- 多维预算（项目、成本中心）和跨月结转。
- 发票附件的内容校验接口（对接 OCR 或发票查验服务）。
- SQLite 存储实现，支持并发读写。
- 导出 CSV 和月度报表模板。

## FAQ

### 审批人休假时单子卡住怎么办？

用转交（transfer）把单子转给代理人：当前审批人执行 transfer 指定新审批人，单子级数不变，审计日志会记录转交。转交后只有新审批人能通过或驳回，提交人不能被指定为审批人。

### 同一张发票填错被驳回，还能重新报销吗？

能。发票号只在草稿、待审、已通过状态下占用；单子被驳回或撤回后发票号释放，修正后新建一张单用同一发票号重新提交即可。

### 某个部门这个月没设预算，还能提交报销吗？

能。没有配置预算的部门加类别加月份组合允许提交和通过，只参与统计、不做额度拦截。需要强管控时，先用 set-budget 把每个组合的月度额度设好，超限提交会被拒绝并留在草稿。

### 金额为什么只能填字符串，不能填小数？

工具内部用整数分计算，避免浮点误差。入口接受字符串（如 "123.45"）、整数和 Decimal，主动拒绝 float 和超过两位小数的金额，防止 0.1 加 0.2 这类误差混进账目。

## 测试

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

测试包含随机对照用例：随机报销单集的预算占用和分组统计与独立暴力重算比对，随机审批动作与独立状态机参考表比对，种子固定可复现。

## 许可证

MIT，见 LICENSE。
