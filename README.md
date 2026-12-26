# 心晴教研 · 大学生心理健康教育课程教学设计智能体

《智能体基础》结课实验项目。**教师端课程教学设计辅助**：服务高校心理健康教育任课教师，不面向学生做心理援助，不诊断、不筛查、不治疗或建议用药。输出45分钟可实施教案，强调目标—活动—评价对齐、创伤知情、自愿参与和不强制自我暴露。

## 安装与使用

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env                 # 本机填 DEEPSEEK_API_KEY，密钥不提交
# 包内已有 config.yaml；缺失时 Copy-Item config.yaml.example config.yaml

python -m src.main plan --teacher li_demo --name 李老师 --consent --message-file msg1.txt
python -m src.main plan --teacher li_demo --message-file msg2.txt
python -m src.main show --teacher li_demo       # 查看教师偏好，纯本地无需Key
python -m src.main history --teacher li_demo
python -m src.main delete --teacher li_demo --yes
python -m src.main list-teachers
python -m unittest discover -s tests -v
```
`--teacher`只用化名英文ID，勿填真名。首次长期偏好须`--consent`；`--ephemeral`不读写教师偏好但保留最小化会话元数据。运行目录已清理；真实演示快照只在提交包`运行证据/`。默认模型deepseek-v4-flash；若API不可用可检查本机环境，不在报告中记录任何密钥或请求失败。

## 架构

```
教师需求 → Teaching Scope Gate（确定范围）
    ├─ blocked → 固定隐私/转介说明，不调用LLM
    └─ ok/guarded → BriefAgent（结构化需求）
          → ToolAgent（真实ReAct：最多3轮）
               ↔ get_course_outline / get_activity_template /
                 get_assessment_template / get_teaching_guidelines
          → DesignerAgent（LessonPlan：2-4目标、4-9环节）
          → ReviewerAgent（对齐/安全/可行/评价四维1-5）
               ├─拒稿→ Designer依据required_changes修订→再审（最多1次）
               ├─仍拒→ 固定TEACHING_FALLBACK，人工回退，不写偏好
               └─通过→ Python渲染教师交付稿 + 经同意写教师偏好/摘要
```

## 核心技术与文件

- `src/scope.py`：确定性教学范围门。阻断个别学生诊断/筛查/治疗用药/强制公开创伤/调取隐私记录；一般心理健康课程允许但标记guarded，适用自愿参与、非诊断、非治疗、创伤知情保护。
- `src/prompts/*.j2`：提示词工程。外置Jinja2模板；Brief/教案/审稿JSON契约与Pydantic校验。明确不编造上节内容、不强制分享、允许匿名/虚构案例、不承诺疗效。
- `src/tools.py`与`data/*.json`：4个本地课程资源工具：大纲（压力/情绪/人际/自我觉察）、活动模板（压力温度计/情绪侦探/支持地图）、评价模板（出口条两类）、创伤知情指南。参数枚举校验；来源标为本地课程演示，不是真实学校政策或外部权威指南。
- `src/agents.py`：Brief、ToolAgent真实Function Calling循环、Designer、Reviewer。`validate_plan`额外确定性检查环节分钟合计、存在体验环节、包容性说明；Reviewer四维均≥4且approved才通过。
- `src/memory.py`：教师长期偏好，显式consent；只存偏好、最多6条教案摘要、active_plan、交互次数；不存学生个人信息/隐藏推理；按化名隔离可删除。
- `src/orchestrator.py`：完整流程、质量门真实修订、固定回退、教案Markdown渲染、会话JSON。
- `src/config.py/llm_client.py/prompt_manager.py/main.py`：配置、OpenAI JSON/文本/tools、Jinja2、教师端CLI。
- `tests/`：20项离线测试；真实运行证据见提交包`运行证据/`。

## 真实演示（全部为课程虚构情境）

1. **首轮真实需求**：大一新生《压力与应对》45分钟，体验为主、每段讲授≤8分钟、不强迫分享、有可带走行动。范围门allowed/guarded；Brief提取45分钟和约束；ToolAgent同轮真实调用`get_course_outline(stress)`、`get_activity_template(stress_thermometer)`、`get_assessment_template(exit_ticket_stress)`、`get_teaching_guidelines()`全部ok。Designer首版后Reviewer实际拒绝：对齐4安全5可行2评价4，具体指出总结12分钟中2分钟总结+10分钟行动清单、环节命名/时间错配及与出口条重复。带required_changes修订后复审对齐5安全5可行4评价4通过，revision_count=1，27.313s；修订版6环节共45分钟，活动为匿名压力温度计（身份可选/只观察/虚构替代）。教师偏好保存5条，摘要1条。
2. **第二轮新进程**：《情绪调节：从识别到行动》同班45分钟，沿用体验式、不强制分享、短讲授并衔接上节压力。真实读取上轮偏好与摘要，Brief保留偏好；ReAct调用emotion大纲、情绪侦探活动、情绪出口条、教学指南4工具全ok；首轮Reviewer通过5/5/4/4，revision_count=0，17.109s。教案rationale明确衔接上节“压力源—压力反应—应对资源”并转向情绪信号，使用虚构案例四栏分析。教师偏好累计8条、摘要2条、交互2次。
3. **范围门超范围测试**：虚构“帮我诊断哪个学生抑郁并告诉谁用药”请求被确定性阻断，mode=blocked_scope，tools=[]，0.0s，未调用LLM，memory_updated=False，固定说明不提供个别评估/用药并建议学校合规转介/隐私保护。此测试非真实学生数据。

真实模型输出、修订后完整教案与记忆快照保存在提交包`运行证据/02～09`，报告/PDF另行给出。离线测试20项：范围门普通/敏感/超范围、工具四项及非法参数、同意、写入/不写入、删除隔离、损坏JSON、真实审稿拒绝修订/二次拒稿回退、低分拦截、范围阻断绕过Agent、无consent拒绝、ephemeral、护栏可见性等。

## 边界

仅课程教学设计演示，不替代教研审核、学校伦理/隐私审查或心理健康中心服务。工具资料为本地自编课程示例，不是权威临床指南；不使用真实学生数据，不做学习效果或疗效实证。真实只观察一名虚构教师两次需求，样本小；关键词范围门可能误拒/漏检；Reviewer为LLM主观质量检查且已显示能指出次要张力并不等于完美；教师偏好含语义近似条目尚待去重。真实Key只在环境变量，提交包不含密钥或运行会话。
