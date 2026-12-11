# 领域库示例：订单履约

> 示例内容为虚构资料，仅展示领域库的组织方式，不代表任何实际项目的业务规则、代码结构或数据模型。

## 术语

| 标准名称 | 别名 | 意义与作用 | 使用上下文 |
| --- | --- | --- | --- |
| 履约单 | 出库单 | 描述一笔订单中需要由某仓库完成的商品交付任务 | 订单确认后按仓库拆分，一笔订单可能对应多张履约单 |
| 波次 | 拣货批次 | 将同一仓库中适合一起处理的履约单组成一次拣货作业 | 仓库开始集中拣货时使用 |
| 运单 | 物流单 | 记录承运商揽收后用于跟踪包裹运输的信息 | 履约单打包完成并交接承运商后产生 |

## 对象与关联关系

```mermaid
erDiagram
    ORDER ||--|{ FULFILLMENT : "按仓库拆分"
    WAREHOUSE ||--o{ FULFILLMENT : "负责履约"
    FULFILLMENT }o--o| PICKING_WAVE : "可加入"
    FULFILLMENT ||--o| WAYBILL : "交接后关联"
```

| 对象 | 关联关系 | 业务含义 |
| --- | --- | --- |
| 订单 | 一个订单可拆成多张履约单 | 用户购买意图及商品明细的来源 |
| 履约单 | 每张履约单关联一个订单和一个仓库 | 仓库执行交付的工作对象 |
| 波次 | 一张波次可包含多张履约单，履约单可未加入波次 | 仓库批量拣货的组织对象 |
| 运单 | 一张履约单最多关联一张当前有效运单 | 承运商运输跟踪凭证 |

## 代码索引

> 下列路径均为虚构占位路径，实际项目中应替换为经核实的路径。

| 领域职责 | 项目/服务 | 目录或符号 |
| --- | --- | --- |
| 运营端履约页面 | `admin-web` | `src/features/orders/fulfillment/` |
| 仓库工作台 | `warehouse-web` | `src/features/picking/` |
| 履约 API | `order-service` | `src/main/java/example/order/fulfillment/` |
| 物流回调 | `logistics-service` | `src/main/java/example/logistics/webhook/` |
| 持久化对象 | `order-service` | `Fulfillment`、`FulfillmentRepository` |
| 数据表 | `order-service` | `fulfillment`、`waybill` |
