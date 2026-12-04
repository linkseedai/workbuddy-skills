# Skills测试

本目录维护技能自身的采集、渲染、PDF、命令启动和打包测试。原后端仓库中的四份Skill测试已移至`tests/cli/`，用例和断言保留，仅调整技能所在路径与子进程环境。评分回归继续位于个人技能的`scripts/test_report_scoring.py`。

需要Python、pytest、httpx，以及可供当前Python导入的`linkseed_cli`模块。可安装Gitee后端仓库的`cli/` Python包，或将其`cli/src`加入PYTHONPATH；这些合同集成测试不要求安装后端服务依赖或启动真实服务器。子进程继承相同环境，不依赖两个仓库相邻放置，也不访问固定本机路径。

从本仓库根目录执行：

```text
python -m pytest tests linkseed-student-growth-report/scripts/test_report_scoring.py -q
```

运行时将个人技能的`scripts`目录加入PYTHONPATH，以便直接导入评分回归使用的同包模块。这里只运行自动化测试，不替代WorkBuddy实际宿主或生产验收。

重新生成完整包：

```text
python install/package_report_skills.py --distribution-root .
```

所有技能正文、引用规范、评分/渲染脚本、包清单和打包逻辑均由本仓库维护。Gitee后端只维护API及CLI能力和对应接口测试。
