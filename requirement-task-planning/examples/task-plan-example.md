# 任务计划示例：项目合同配置

> 示例中的 `contract-service` 和 `admin-web` 是虚构的业务仓库。下文路径相对于各自仓库根目录，文件、函数和业务数据用于演示任务写法。

## 任务树

```mermaid
flowchart TD
    P[父任务：项目合同配置可用<br/>状态：In Progress]
    P --> B[子任务 A：保存项目合同配置<br/>状态：Done]
    P --> F[子任务 B：配置页面与校验<br/>状态：In Progress]
    P --> I[子任务 C：项目入口读取配置并跳转<br/>状态：Todo]
    P --> V[子任务 D：跨端流程验收<br/>状态：Todo]
    B --> F
    B --> I
    F --> V
    I --> V
```

## 任务明细

### 父任务 P：项目合同配置可用

- **目标**：用户可以配置项目合同，并从项目入口到达正确的合同页面。
- **涉及项目**：后台服务、管理端。
- **修改项汇总**：A 增加项目合同配置的保存和读取能力，B 实现配置表单和提交反馈，C 更新项目入口的读取与跳转逻辑，D 补充并执行跨端测试用例。
- **测试用例（由子任务 D 执行）**：
  - **E2E-1 配置后进入合同页**。企业已开通相关产品且用户有项目编辑权限。创建项目、保存合同配置，再从项目入口进入合同页。预期配置被持久化，合同页展示对应项目的配置。
  - **E2E-2 未开通产品时进入入口**。企业未开通相关产品。用户从项目入口执行签合同操作。预期系统按已确认规则提示并导航，不进入合同配置或签署页面。
  - **E2E-3 历史项目继续可用**。项目创建于配置功能上线前且没有合同配置记录。用户从项目入口执行相关操作。预期按已确认的默认规则处理，其他既有项目功能可继续使用。
  - **E2E-4 配置保存失败**。用户有项目编辑权限，但保存配置的接口返回错误。用户提交配置并尝试从项目入口继续。预期页面保留输入并显示失败反馈，入口不把未保存配置当作已生效配置。
- **完成条件**：子任务 A、B、C 完成，E2E-1 至 E2E-4 全部通过。
- **状态**：`In Progress`

### 子任务 A：保存项目合同配置

- **父任务**：P
- **目标**：后端保存并返回项目合同配置。
- **修改** `contract-service` 仓库的 `src/projects/contractConfig.ts`。在配置读写入口复用项目权限检查和按项目 ID 存取配置的接口，对应下方用例 1–3。

  ```text
  saveConfig(user, projectId, input):
      requireProjectEditor(user, projectId)  # 无权限时在写入前返回拒绝
      return configs.upsert(projectId, input)

  readConfig(projectId):
      saved = configs.findByProject(projectId)
      if saved is absent: return {configured: false}
      return {configured: true, config: saved}
  ```
- **依赖**：无。
- **测试用例**：
  1. **保存并读取配置**。前置条件是测试项目存在且用户有编辑权限。提交完整配置后再读取详情，预期接口成功且返回值与提交值一致。
  2. **读取历史项目**。前置条件是项目没有合同配置记录。读取详情，预期接口按已确认规则返回默认值，不报空指针或数据不存在错误。
  3. **无权修改**。前置条件是当前用户不属于该项目。提交配置，预期请求被拒绝且数据库配置不变。
- **执行方式**：后端服务测试与接口集成测试。
- **状态**：`Done`

### 子任务 B：配置页面与校验

- **父任务**：P
- **目标**：管理端展示合同配置表单并提交配置。
- **修改** `admin-web` 仓库的 `src/pages/projects/ContractSettings.vue`。在页面初始化及表单提交处接入配置接口，对应下方用例 1–3。

  ```text
  onOpen(projectId):
      saved = await api.readConfig(projectId)
      draft = saved.config if saved.configured else formDefaults
      renderContractForm(draft)

  onSubmit(draft):
      if saving: return
      if invalid(draft): return showFieldErrors()
      saving = true
      try: showSaved(await api.saveConfig(projectId, draft))
      catch error: showSaveError(error)  # 保留 draft 供重试
      finally: saving = false
  ```
- **依赖**：A，需先确定可用的数据契约。
- **测试用例**：
  1. **配置表单展示**。前置条件是用户打开项目配置页。预期显示已确认的字段、可选规则和默认值，页面内容与对应设计稿一致。
  2. **成功保存**。填写有效配置并提交，预期调用配置接口一次，成功后页面展示已保存值。
  3. **保存失败**。模拟配置接口返回错误，预期页面保留用户输入并显示错误反馈，不显示保存成功。
- **执行方式**：页面 lint、构建和人工交互测试。
- **状态**：`In Progress`

### 子任务 C：项目入口读取配置并跳转

- **父任务**：P
- **目标**：项目入口根据配置进入对应页面。
- **文件修改项**均位于 `admin-web` 仓库。用例 1–3 从列表和详情两个入口分别执行。

  | 操作及文件 | 定位点 | 伪代码 |
  | --- | --- | --- |
  | 修改 `src/pages/projects/ProjectList.vue` | 行内合同按钮 | `onClick(row) → openContract(row.projectId)` |
  | 修改 `src/pages/projects/ProjectDetail.vue` | 详情页合同按钮 | `onClick() → openContract(currentProject.id)` |
  | 新增 `src/navigation/openContract.ts` | `openContract(projectId)` | 使用下方分支选择目标页面 |

  ```text
  openContract(projectId):
      if productDisabled: return showExistingActivationPrompt()
      try: saved = await api.readConfig(projectId)
      catch error: return showReadError(error)
      page = ContractPage if saved.configured else ContractSettings
      navigate(page, projectId)
  ```
- **依赖**：A，入口判断依赖配置读取能力。
- **测试用例**：
  1. **已有配置**。详情接口返回完整配置，用户点击项目入口，预期进入已确认的合同页面并带上正确项目标识。
  2. **缺少配置**。详情接口返回未配置状态，用户点击项目入口，预期进入已确认的配置页面。
  3. **读取失败**。详情接口超时或返回错误，用户点击项目入口，预期显示失败反馈且不跳转到合同页面。
- **执行方式**：前端自动化测试或人工操作测试，覆盖每个入口实现。
- **状态**：`Todo`

### 子任务 D：跨端流程验收

- **父任务**：P
- **目标**：验证配置、项目入口和合同页面形成完整用户流程。
- **新增** `admin-web` 仓库的 `tests/manual/project-contract.md`。在 E2E-1 至 E2E-4 四个用例下写入测试数据、操作和断言，执行时逐项记录实际结果。人工测试伪代码如下。

  ```text
  E2E-1  已开通，项目 P 有编辑权限 → 保存配置 X，从列表重新进入 P → 断言合同页显示 P 和 X
  E2E-2  未开通 → 点击 P 的合同入口 → 断言出现开通提示，合同页未打开
  E2E-3  历史项目 P 无配置记录 → 在详情页点击合同入口 → 断言打开 P 的配置页并显示默认值
  E2E-4  P 已保存 X → 改填 Y，模拟保存失败 → 断言表单保留 Y 并提示失败，再从入口进入仍显示 X
  ```
- **依赖**：B、C，需等待两端入口和页面实现完成。
- **测试用例**：
  1. **E2E-1 配置后进入合同页**。前置条件是企业已开通相关产品且用户有项目编辑权限。创建项目、保存合同配置，再从项目入口进入合同页。预期配置被持久化，合同页展示对应项目的配置。
  2. **E2E-2 未开通产品时进入入口**。前置条件是企业未开通相关产品。用户从项目入口执行签合同操作。预期系统按已确认规则提示并导航，不进入合同配置或签署页面。
  3. **E2E-3 历史项目继续可用**。前置条件是项目创建于配置功能上线前且没有合同配置记录。用户从项目入口执行相关操作。预期按已确认的默认规则处理，其他既有项目功能可继续使用。
  4. **E2E-4 配置保存失败**。前置条件是用户有项目编辑权限且保存配置的接口返回错误。用户提交配置并尝试从项目入口继续。预期页面保留输入并显示失败反馈，入口不把未保存配置当作已生效配置。
- **执行方式**：集成环境人工端到端测试，记录环境、测试数据、步骤和实际结果。
- **状态**：`Todo`

## 依赖摘要

| 前置任务 | 后续任务 | 原因 |
| --- | --- | --- |
| A | B | 配置页面需要依赖已确定的保存与读取契约 |
| A | C | 项目入口需要读取保存的配置 |
| B、C | D | 端到端验收需要配置页和项目入口均可用 |

## 推进顺序

1. 先执行叶子任务 A 的测试用例，全部通过后将 A 标记为完成。
2. A 完成后执行 B 和 C。两者之间没有依赖，可以并行推进，各自的测试用例通过后再标记完成。
3. B、C 都完成后执行 D 的端到端测试用例，全部通过后将 D 标记为完成。
4. A、B、C、D 均完成后，核对 D 已记录的 E2E-1 至 E2E-4 结果全部通过，再将父任务 P 标记为完成。

示例中的 `Done` 只表示假设该任务已完成并通过其列出的测试用例。实际任务必须根据真实执行与验证结果更新状态。
