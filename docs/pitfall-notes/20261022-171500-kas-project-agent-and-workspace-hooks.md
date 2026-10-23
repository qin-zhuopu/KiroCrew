# KAS 会话跑不了 aidlc：项目级助手被拒 + 工作区 hooks 不执行

- 症状 1：选 `aidlc` 助手发消息，报 `cannot project agent 'aidlc' onto KAS: agent spec ~/.kiro/agents/aidlc.json is unreadable`。
  根因：KAS 投影只读用户级 `~/.kiro/agents`，`aidlc config --harness kiro-ide` 装的是项目级 `<项目>/.kiro/agents/aidlc-aidlc.md`。
  修法：`acp/harness/kas.py::_agents_dir_for`——用户级没有这个助手时，才回落到会话工作目录的 `.kiro/agents`（用户级同名的永远优先，不能被项目覆盖）。
- 症状 2：助手能跑，但 aidlc 回「Kiro is not running AI-DLC's hooks in this folder」。
  根因：v3 引擎只有在 `initialize` 的 `clientCapabilities._meta.kiro.hooks = {enabled: true, v2: true}` 时才执行 `.kiro/hooks/*.json`；Crew 默认不声明（怕和自己的 hook 重复）。出处：aidlc 仓库里的 Kiro IDE 接入说明（docs/guide/harnesses/kiro-ide.md，不在本仓库）。
  修法：环境变量 `KIROCREW_KAS_WORKSPACE_HOOKS=1` 时声明它（dev 容器的 env 文件已加）。Crew 自己的 hooks.json 为空，没有重复执行问题；非空时需复核。
- 避免：报错只提用户级路径，看不出是「项目级助手」；hooks 不跑时引擎也不报错，只能读 aidlc 自己的文档。
