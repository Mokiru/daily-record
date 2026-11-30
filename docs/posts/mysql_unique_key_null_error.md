---
date: 2026-11-30
categories: [数据库]
tags: [MySQL, 唯一索引, NULL语义, 软删除, 生成列]
---

# MySQL 唯一索引含可空列导致去重失效：软删除表的正确唯一键设计

## 问题现象

`app_permission` 表（应用-用户授权）采用软删除设计，唯一键为：

```sql
UNIQUE KEY (app_id, user_id, enterprise_id, deleted_at)
```

约定：生效行 `deleted_at = NULL`，撤销时置 `NOW(3)`。设计意图是"同一 (app, user, enterprise) 组合至多一条生效记录，历史撤销行任意多条共存"。

实际运行中发现：**同一组合重复插入生效行全部成功**，唯一键形同虚设，连 `INSERT IGNORE` 的防重语义也一并失效（它只在撞键时才 IGNORE，根本不撞键就照插不误）。

## 根因

**MySQL 唯一索引对 NULL 不去重**：唯一键中只要任意一列为 NULL，该行就不参与唯一性比较。

而本设计中所有生效行的 `deleted_at` 恒为 NULL，即唯一键恒为 `(app_id, user_id, enterprise_id, NULL)`——**恰恰是业务上最需要去重的那批行，永远不撞键**。NULL 不去重的"豁免"作用在了生效行上，而不是设计者以为的历史行上。

错误的设计假设长这样：

> "活跃行 deleted_at=NULL 保证至多一条生效记录，历史行带时间戳任意多条共存。"

这句话的前半句是错的。NULL 不去重意味着生效行之间互不冲突；后半句"历史行任意多条"倒是成立的，但成立的原因是时间戳各不相同，跟 NULL 语义无关。一个含可空列的唯一键，对"该列为 NULL 的行"**完全不提供约束**。

雪上加霜的是，键内其他业务列（如 enterprise_id）也允许 NULL，任何一列为 NULL 都整行豁免，去重漏洞被进一步放大。

## 修复方案：虚拟生成列进唯一键

把"是否生效"映射成一个**非 NULL 的常量**，让生效行真正参与唯一比较：

```sql
ALTER TABLE app_permission
  ADD COLUMN active_flag tinyint
  AS (IF(deleted_at IS NULL, 1, NULL)) VIRTUAL;

ALTER TABLE app_permission DROP INDEX app_permission_pk_2;
ALTER TABLE app_permission
  ADD UNIQUE KEY app_permission_pk_2 (app_id, user_id, enterprise_id, active_flag);
```

效果：

| 行类型 | deleted_at | active_flag | 唯一约束 |
|--------|-----------|-------------|----------|
| 生效行 | NULL | 1 | 同组合第二条必然撞键，数据库强制唯一 |
| 历史撤销行 | 时间戳 | NULL | 不进唯一键，任意多条共存 |

关键性质：

1. **生成列全自动跟随**：flag 永远等于表达式对当前行 deleted_at 的计算结果，禁止显式写入，不存在失同步；撤销 UPDATE 执行的同一事务内索引条目即更新。
2. **批量撤销永不撞键**：撤销行 flag=NULL，即使同一毫秒撤销同组合多行也互不冲突（旧方案用秒级时间戳时这里会撞键，曾被迫升 timestamp(3)，新方案下该问题彻底消失）。
3. **Java 代码零改动**：所有查询仍是 `deleted_at IS NULL`，语义不变。生成列对 MyBatis-Plus 透明——实体不映射它，INSERT/UPDATE 语句不会碰它。
4. **查询不需要改成 active_flag=1**：`WHERE app_id=? AND user_id=? AND enterprise_id=? AND deleted_at IS NULL` 前三列已命中索引最左前缀，定位到个位数行后再过滤 IS NULL，代价可忽略。索引负责写入约束，查询靠前缀定位，各司其职。

备选方案对比：哨兵值方案（`deleted_at NOT NULL DEFAULT '1970-01-01 00:00:01'`）约束等价，但要全量改写 IS NULL 条件、迁移存量 NULL、实体语义变魔法值，改动面大，故弃用。

## 存量库迁移要点（顺序不能乱）

1. **先回填键内 NULL 业务列**（enterprise_id 从 app_info 回填，回填不了的置撤销态），再收紧 NOT NULL——键内任何可空列都是去重豁免通道；
2. **先摘旧唯一键，再清洗重复数据**：清洗 UPDATE 给同组多行置相同的 NOW(3)，若旧键（含 deleted_at）还在会自己撞自己；
3. **清洗重复生效行**：每组保留一条（如最小 id），其余置撤销态留痕，然后才能 ADD UNIQUE KEY，否则建索引直接失败；
4. VIRTUAL 生成列加列是纯元数据操作，秒级完成，不重建表（STORED 则需重建）。

## 经验教训

1. **唯一键里放可空列前，先问"NULL 行是谁"**。如果 NULL 行恰是需要约束的主体（如软删除表的生效行），这个唯一键就是装饰品。"NULL 不去重"是 MySQL 的基本语义，但把它放进唯一键设计时极易想当然地以为约束仍然生效。
2. **约束是否生效要实测，不能靠推理**。插入两条同组合生效行试一下，十秒钟就能证伪的设计假设，却在线上跑了很久——因为 INSERT IGNORE 把"约束失效"伪装成了"防重正常"（不报错、也不拦截）。
3. **软删除 + 唯一约束的标准解**：生成列把"生效"映射为非 NULL 常量进唯一键，既保审计历史又保当前状态唯一，且对 ORM 和查询完全透明。此模式适用于一切"活跃行唯一、历史行多条"的表。
4. **同类缺陷要横向排查**：项目里 robot 表的 robot_pk 是同一模式，且其"先查后插"路径产生重复行后会让 selectOne 抛 TooManyResultsException，直接打断登录——约束失效的后果不止数据冗余，还可能是可用性故障。
5. 该方案依赖 MySQL 系"NULL 不去重"语义与 8.0 虚拟列索引能力；迁移到把 NULL 视为相等的数据库（如 SQL Server）时前提反转，需重新评估。