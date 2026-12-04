# 配套后端、CLI与技能包

后端维护源：[Gitee linkseed-api](https://gitee.com/linkseed-academy/linkseed-api)。CLI维护源码在该仓库`cli/`。两个报告Skill的正文、元数据、引用规范、实现脚本、测试和打包均由本GitHub仓库独立维护，Gitee后端不保留详细Skill内容；本次不操作其他GitHub CLI仓库。

## 对应代码

- 后端功能分支：`feat/report-query-sync-20261204`。
- API/CLI兼容能力基线：[d3a592a1543c4a7091f7cf69fe6ef9f5e738ebee](https://gitee.com/linkseed-academy/linkseed-api/commit/d3a592a1543c4a7091f7cf69fe6ef9f5e738ebee)。后续仓库分离不改变这批接口能力，该提交不再作为Skill维护源。
- 已合入的远程master：`c569d1a11bdc1354de7f39a9827227e579cf57c9`。
- CLI源码版本：0.1.2；需从同步后的Gitee源码构建。同步前原生归档不代表本次源码构建。
- 技能仍为`linkseed-student-growth-report`和`linkseed-class-diagnosis-report`；individual/by group是使用模式，没有新增报告技能。

## 完整包与校验

`dist/report-skills.json`记录本仓库两个报告的26份文件哈希、独立ZIP、套件、连接器和tar校验值。使用本仓库`install/package_report_skills.py`生成完整包；源码、独立ZIP、套件、连接器和tar一致。旧包应整体替换，不能只复制SKILL.md。四份采集/渲染/PDF/命令测试已从后端移至本仓库`tests/cli/`，保留原有用例和断言，另有独立打包回归；执行方式见tests/README.md。

新报告要求CLI0.1.2的learning query/report与匹配后端；缺少能力时应明确报错并提示更新对应组件。升级技能不会自动部署后端、迁移数据库或更新CLI程序。普通用户仅本人，管理员可指定个人、班级或学生集合。报告正文不展示技术版本号，内部规则和哈希保留。

## 已有验证与边界

合入主分支后，264项相关自动化回归及19项教学测试通过；timeline范围修复后58项相关定向回归通过；签名补全后47项相关回归通过。后两组含已有子集，不能直接累加为唯一测试总数。后端src、cli/src、tests原类型门禁0错误0警告；独立Standards/Spec审查证明及合并细节见[Gitee同步记录](https://gitee.com/linkseed-academy/linkseed-api/blob/d3a592a1543c4a7091f7cf69fe6ef9f5e738ebee/docs/product/2026-12-04-report-query-master-sync.md)。

WorkBuddy验收按用户要求停止，保留43基准中37完整通过、1部分、5未完成；没有恢复宿主测试。其数据为受控本地SQLite，不是生产学生数据；未证明其他机器仅一句话就能自动发现技能并完成报告。

本次为功能分支与Skills候选提交，不等于远程默认分支、服务器、数据库、原生CLI Release或CDN已更新。安装后应确认CLI版本、后端能力与宿主实际加载的同名完整技能目录。
