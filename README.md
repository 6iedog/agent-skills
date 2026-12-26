# agent-skills

6iedog 的个人 Agent Skills 仓库。通过 [`skills`](https://github.com/vercel-labs/skills) CLI 安装，可用于支持 Agent Skills 的智能体。

## 安装

```bash
# 查看可安装的技能
npx skills add 6iedog/agent-skills --list

# 安装全部技能到当前项目
npx skills add 6iedog/agent-skills

# 只安装指定技能
npx skills add 6iedog/agent-skills --skill component-create

# 全局安装到 Trae CN
npx skills add 6iedog/agent-skills -g -a trae-cn -y
```

| 参数 | 作用 |
|---|---|
| `-g` | 安装到用户级，供所有项目使用；不加则安装到当前项目 |
| `-a <agent>` | 指定智能体，例如 `trae-cn`、`claude-code` 或 `cursor`；`'*'` 表示全部 |
| `--skill <name>` | 只安装指定技能，可重复使用；`'*'` 表示全部 |
| `--list` | 只列出可安装的技能，不安装 |
| `--copy` | 复制文件而非创建链接 |
| `-y` | 跳过确认 |

## 可用技能

| 技能 | 用途 | 适用场景 |
|---|---|---|
| `component-governance` | 建立和维护项目组件提示词集，审查组件并统一视觉风格 | 初始化组件规范、维护项目组件共识、审查存量组件 |
| `component-create` | 为具体组件消歧并编写组件规格 | 新建组件、描述不明确、补充组件规格 |
| `conversation-decision-log` | 将对话中确认的决策和待确认问题整理到项目文档 | 需求讨论需要保留决策依据时 |
| `daily-brief` | 生成含图片和逐条语音的单文件新闻早报，领域由调用方指定 | 生成每日简报、行业晨报或近期动态汇总 |
| `requirement-discovery` | 从模糊想法逐轮澄清需求，并用图示或交互草图对齐理解 | 只有一句话、想法或模糊愿望时 |
| `requirement-understanding` | 分析业务说明并整理需求 | 提出新功能、澄清或纠正需求理解 |
| `requirement-task-planning` | 将已确认需求拆解为含依赖和测试用例的任务计划 | 制定实施计划或推进尚无任务树的需求 |
| `requirement-task-execution` | 根据现有需求和任务状态接续实现与验收 | 实现功能、执行任务或继续上次的需求 |
| `weread-podcast-transcript` | 从微信读书 Android 客户端缓存提取有声书或播客的 AI 语音转文稿，按专辑生成目录和带时间戳的分集文稿 | 导出播客全集文稿或按时间点查找内容 |
| `weread-book-export` | 从微信读书 Android 客户端本地缓存解密电子书（`.res` 包）并导出 EPUB + Markdown | 导出已缓存电子书为 epub/md、解密本地书籍缓存 |

## 相关

- [`skills` CLI](https://github.com/vercel-labs/skills)
- [技能目录站 skills.sh](https://skills.sh)
