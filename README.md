# LinkSeed 教师学情套件

包含原有个人成长、班级/指定学生群体两个报告技能，以及登录和路由连接器。周/月与真实快照对比纳入群体技能；独立team入口已退休。

后端与CLI源码维护在[Gitee后端仓库](https://gitee.com/linkseed-academy/linkseed-api)，CLI位于其中的`cli/`；本GitHub仓库只同步技能、连接器和相应安装包。配套后端功能分支为`feat/report-query-sync-20261204`，来源提交[`d3a592a`](https://gitee.com/linkseed-academy/linkseed-api/commit/d3a592a1543c4a7091f7cf69fe6ef9f5e738ebee)，已包含Gitee master `c569d1a`。来源、校验与验收边界见[后端兼容说明](BACKEND-COMPATIBILITY.md)。

| 报告技能 | 安装标识 | 候选包 |
| --- | --- | --- |
| 个人成长报告 | linkseed-student-growth-report | dist/linkseed-student-growth-report.zip |
| 班级或指定学生群体报告 | linkseed-class-diagnosis-report | dist/linkseed-class-diagnosis-report.zip |

ZIP根目录含SKILL.md。套件包包含两个报告技能和连接器；连接器包也内含两个报告技能，避免只更新路由而继续调用本机旧模板。包版本、完整文件哈希见dist/report-skills.json。

新报告候选要求CLI 0.1.2的learning query/report及相应后端能力。后端、CLI、技能包分别部署/安装；只更新技能不会自动更新程序或服务器。缺能力明确提示升级，不回退宽范围旧报告。内部版本保留用于审计，公开报告标题、正文和文件名不显示技术版本。

更新后完全退出并重开WorkBuddy，确认本次加载的是两个同名新技能，检查learning query/report帮助与后端能力。安装器完成新套件后将旧独立team目录移到skills目录外的可恢复归档，保留用户文件。

普通用户仅分析本人；管理员可以指定个人、班级或学生集合。精确内容参数分别为learning-plan-ids、activity-ids和flashcard-lesson-ids，时间按上海实际行为，最大十二日历月。周期使用granularity week/month；没有旧快照不能还原历史完成数。原始查询JSON和分析Markdown是内部证据；匿名成品只转发渲染器输出的HTML、PNG、PDF和提纲。

手动导入ZIP或复制同名目录安装。CDN一键安装入口仍需正式发布后才提供此候选；当前本地改动不表示GitHub、CDN或后端已经更新。发布使用install/publish.sh，按独立授权执行，版本目录不可覆盖。平台验证与正式CLI候选在配套验收报告中分别记录，缺失平台不标为已发布。
