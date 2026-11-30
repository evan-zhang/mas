# 本标准仓库的维护规则

先读OVERVIEW.md、CONSTITUTION.md与START-HERE.md。新项目采用 MAS 时只交付 [规则包](rules/README.md)（装进项目根目录 .mas/ 的三样：rules/、CONSTITUTION.md、VERSION），不安装可执行代码；MAS 自含，不依赖其他框架的文件或链接。可执行安装已退役；接续旧工单按规则包 README 的「已有工单」。本库维护通用标准和合成样例，不承载真实项目聊天、凭据、企业课程或运行数据。

- 不绑定厂商、邮箱、主机、业务项目；不要从研究工作区复制原始资料。
- 改规范同步规则包、角色文件和测试，行为变更在CHANGELOG中记录；版本固定。
- 验证：`python3 -m unittest discover -s tests -v`。
- 作者不自批重要改动，独立review实际工件；首次引导发布由用户授权，保留独立审查与远端复验回执。
- 不假设本库实现了整套runner/daemon/OS隔离。项目已有治理流程时不复制不覆盖，冲突按 rules/RT.md「与项目既有治理冲突」处理。
