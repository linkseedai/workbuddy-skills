---
name: linkseed-student-growth-report
description: 通过 LinkSeed CLI 生成个人数学学习报告，基于原始课堂证据计算五维百分制评分，输出家长PDF、长图、HTML、转发文案和独立证据附录。适用于单个学生的阶段学习复盘及报告导出。
metadata:
  version: "3.1.0"
---

# LinkSeed 个人数学学习报告

让家长快速知道孩子会什么、需要补什么、下次怎么练。主图采用紫色紧凑布局：总体表现、知识与能力、本期表现或可比变化、最多三条建议。

## 取数

`<skill_root>` 是本 SKILL.md 所在目录的绝对路径。用绝对脚本路径执行，产物写到用户工作区或指定目录。以下命令中的 `<skill_root>` 必须替换为该目录，不依赖当前工作目录。先检查 `linkseed learning query --help` 与 `linkseed learning report --help`，需要闪卡或周期而缺少对应能力时明确升级CLI；后端缺少能力则明确升级后端，不换旧模板冒充成功。

先检查 `linkseed auth whoami --json`。未登录时按 CLI 登录说明完成身份认证，不从数据库或配置文件复制凭证。

```bash
python "<skill_root>/scripts/fetch_student_data.py" --user-id 9 --from 2026-10-01 --to 2026-11-25 --out out/evidence.json
```

日期按上海时区实际行为时间筛选，`--to` 包含当天。按周或月时，确认颗粒度并传 `--granularity week` 或 `--granularity month`，需要显式 from/to；不猜分界日。旧 `--split-date` 会给出迁移说明，不能用它替代周/月。

```bash
python "<skill_root>/scripts/fetch_student_data.py" --user-id 9 --from 2026-10-01 --to 2026-11-30 --granularity month --out out/evidence.json
python "<skill_root>/scripts/fetch_student_data.py" --flashcard-lesson-ids 20,21 --out out/flashcards.json
```

`--flashcard-lesson-ids` 指一个或多个整套闪卡内容，不是单卡或事件ID。只选闪卡不额外采集学案，只选学案/活动不额外采集闪卡，只给时间则联合采集；可同时指定两类内容并分别筛选。`learning_usage` 保留实际CLI查询与周期分析，默认只读；闪卡打开不参与五维或知识掌握评分。只有闪卡时，学案能力待观察仍可导出，正文应写使用事实而非能力判断。

先确认要分析的学生与课程范围。普通用户仅查本人；管理员可指定一个学生。用户只说“生成报告”且未说明期间或明确课程时，先澄清，不默认读取全部历史。角色以 `whoami` 与服务端校验为准，不按“学生／老师”的自称判断。

指定内容或活动时使用现有采集入口的 `--learning-plan-ids 123,456` 与 `--activity-ids 21,22`，支持单个或多个；前者是学案内容，后者是学生的一次学习。可与 `--from`、`--to` 同时使用，同类列表取并集、不同条件取交集。按 ID 查询也受一年上限约束；不能用关键词认定同一门课。

闪卡、周期及仅时间请求通过 `learning query` 精确采集，周期用 `learning report` 复算；原有仅学案精确请求仍可通过 `activities list` 查询；详情用 `activities show <id> --report-evidence` 及同一 from/to 读取。日期按上海时区解释，to 包含当天，from/to 必须成对，最多连续十二个日历月。完整翻页；返回其他用户、学案或活动时停止，不将错误数据交给评分器。服务器缺少 `activity-query-v1` 能力标记时明确要求更新后端，不回退为宽范围查询。

服务器须支持 `activities show <id> --report-evidence --json`。缺少该能力就停止并说明需要更新服务器，不用旧汇总数假装原始证据。

默认只读，不自动补点评或派课。原始证据评分不依赖补写旧点评；用户明确另行要求写操作时，按对应CLI权限与授权边界处理。

## 提取观察与计算分数

阅读 [评分与引用规范](references/scoring-rubric.md)。检查每节已完成练习的原始作答、判决、先前提示和需要时的手写图片，以及已完成微课中的口述或文字解释，编写 `observations.json`。微课只用于表达与说理，不能据此判断独立解题或知识掌握。不能从旧点评或四档等级直接推算百分制。

```bash
python "<skill_root>/scripts/compile_report.py" --data out/evidence.json --observations out/observations.json --out out/bundle.json
```

模型只识别行为，程序计算100/50/0及均值。每课每观察点只能有一条；缺证据不计分。表达与说理只评“解释理由、完整回答”，两项等权；允许符合年龄的简短口语，不要求复述整道题。其余四维仍各三个观察点。

每个维度分别要求：本期有效证据来自至少两个不同的已完成活动，且该维度全部观察点有证据。表达可用微课或练习，其余四维只用练习。同一活动中的多次问答或重复提交只算一次；不要求每个观察点各出现两次。未达到门槛只让该维度待观察，仍可生成报告。失败应修正引用或删除无法支持的观察，不修改程序绕过校验。

提取后逐项复核老师提示、真实作答及需要时的全部手写图片，核实后在观察文件写 `"review_status": "reviewed"`。没有复核的文件可以计算预览数据，但不能导出最终报告。复核由执行本技能的助手完成，不需要另设用户审批。

消息编号与实际时间有倒序的历史记录不用于评分和首次作答统计，完成活动次数仍保留。不能修补数据库时间来凑齐评分。老师称赞“已验算”而草稿没有对应算式时，以真实草稿为准。局部图片不能证明完整草稿已验算。

后端源码环境另提供 `scripts/annotate_student_report.py" --data <证据文件> --out-dir <目录>`，使用已注册的模型抽取观察、保存逐课缓存，不写数据库。独立ZIP环境由当前助手按同一规范提取，不要求安装后端依赖。

已有复核后的练习观察时，可用 `--microcourses-only` 单独生成微课补充文件，再复核并合并其中expression两项；不要覆盖原来的练习观察。

## 写家长报告并导出

按 [报告字段规范](references/report-schema.md) 编写 `report.json`，每项判断和建议引用真实证据。写具体行为，不写思维类型、潜能、内化、迁移期或无依据的进步；不将作答要点称为完整题目。

“待观察”只代表尚未满足给分条件。有口述证据时仍要写出孩子实际说清了什么，再说明缺少的观察，不能笼统写成“没有表达记录”。

```bash
python "<skill_root>/scripts/render_report.py" --data out/bundle.json --report out/report.json --out-dir out
```

默认输出PDF、HTML、2×PNG、微信转发文案和证据附录HTML。附带闪卡/周月数据时在独立模块展示，导出时重新核对CLI分析，不能改其中数字；CLI不在PATH时向取数和渲染均传 `--cli-cmd`。PDF直接从同一份HTML打印，保留中文文本和矢量图表，使用A4纸张；常规报告一页，增加模块后按版面自动分页。导出需要本机Chrome或Edge，与PNG共用浏览器环境，不额外安装PDF Python库。

只需PDF时加 `--no-png`；只需HTML和PNG时加 `--no-pdf`；只需HTML及文案时两个选项都加。数字和图表只能来自已编译数据，渲染前会复算。任一未跳过的导出失败都返回非零；旧PDF不会被当成本次成功结果。

目视检查主图和PDF每页完整、中文清楚、图表未裁切，状态与说明一致；附录保留评分记录和引用，不能把这些明细重新塞回主图。常规主图约1120×1400—1680基准尺寸，正文约550—750字；证据少时缩短，不为凑字数编结论。

报告标题、角标、正文、附录和转发文案不展示技术版本号。文件名使用学生与统计期间；缺少期间时使用报告日期或“本期”。内部数据结构及评分规则版本保留在数据文件中，历史报告文件保留。

## 历史兼容

V2输入仍走历史渲染器；需要旧采集流程时显式加 `--legacy-v2`。旧字段见 [V2字段规范](references/report-schema-v2.md)。V2档位不转成V3分数，历史文件不覆盖。

活动的完成状态以采集时为准。期间有记录且当前已完成的活动，不能写成在该期间完成；没有历史快照时，主图、正文和转发文案统一使用“本期有记录、当前已完成”的口径。

当活动report_evidence.prior_context_complete为false，表示查询期之前还有课堂记录未纳入。该活动仅保留期间活动与提交计数，不编写任何非unknown评分观察、不认定首次答对，也不参与前后比较；报告说明记录不足，不能把先前提示或揭晓当成从未发生。

采集期间如提示“Activity list changed while paging”，表示活动列表发生变化或分页重复。停止当前报告并重新取数；不得把重复项静默删掉后继续，因为同时可能漏掉其他活动。持续发生时告知使用者，不能以部分结果宣称完整报告。
