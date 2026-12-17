# T+1 基金交易制度 — 统一业务规则层

所有者核心业务约束（2026-12-17）：T+1 为私人基金管理系统核心规则，量化分析、决策、收益核算、订单管理、回测必须经统一规则层，禁止各模块自实现不同 T+1 判断。仅模拟/决策/核算，不接实盘，模拟结果不冒充真实交易。

## 实现
`backend/app/trading_rules.py`（唯一实现，后续模块只准调用）：
- `TradingCalendar`：交易日判断/顺延。**日历真实性**：尚无权威节假日数据源，默认周一至周五且 `calendar_basis=weekday_only_holidays_not_configured` 明示口径；调用方注入法定/交易所假期集合，或 `calendar_from_nav_dates()` 以真实净值披露日为据。调休上班日不是交易所交易日，默认不加入。
- `timing_for_submission(submitted_at, order_type, ...)`：T 日 15:00（Asia/Shanghai）前且交易日→当日净值（未知价），15:00 起或非交易日→下一交易日净值；确认日=T+1 交易日；赎回到账与确认分离（到账滞后须按基金传入，未知保持 None 不假设）；份额可赎日单独计算。时间戳必须带时区，naive 拒绝。
- `execution_for_signal(signal_created_at, data_available_at)`：回测/决策执行入口，提交不早于信号与数据可用时间，T 日收盘后数据绝不按 T 日净值成交（防未来函数/前视偏差），下一可交易时点执行、T+1 确认。
- `conversion_timing`：转换拆赎回腿+申购腿顺序处理，费用分腿。
- `OrderTiming` 字段严格分离：signal_created_at / submitted_at / trade_date / nav_date / confirm_date / confirmed_at / available_at / cash_arrival_date / settlement_status / settlement_rule / calendar_basis。
- `SimulationLedger`：申购现金预留防重复使用；未确认不计正式持仓；赎回份额提交冻结、确认移除、到账才入现金（应收款分离）；申购/赎回费率参数化；确认必须有 nav_date 当日净值，缺失保持 pending，绝不用后续净值定价。

## 现有结构审计与 migration 决策
现有系统无订单表：`holding_entries` 为持仓账本条目（day/shares/cost），量化回测为 walk-forward 评分验证（无订单模拟）。本阶段**不新增 migration、不改账本表**，规则层以纯模块+模拟账本交付；待订单持久化获授权时，再按 OrderTiming 字段建表（signal_created_at/trade_date/nav_date/submitted_at/confirmed_at/available_at/settlement_status/settlement_rule 直接映射，避免重复建模）。

## 测试证据
`backend/tests/test_trading_rules_t1.py` **8 项全过**：正常 T+1 确认、15:00 前后（含恰 15:00、UTC 换算、naive 拒绝）净值日期差异、周五申请周一确认/周六顺延、节假日顺延（注入日历）+默认日历口径标注、未确认不增加正式持仓+现金预留防重复+缺净值不确认、赎回确认与到账分离（冻结防重复赎回、费用、到账日入账、未知滞后不假设）、回测信号无未来泄漏（盘后信号→次日净值、周五晚→周一净值周二确认）、转换双腿顺序。

## 后续模块接入要求
信号/新闻驱动的任何模拟下单、回测执行、收益核算的份额变动时点，必须调用本层；新闻发布时间/行情时间/净值日期/申请/确认五时分离，新闻关联的 available_at 口径与本层 execution_for_signal 衔接（新闻盘后发布→下一交易日净值）。
