# C20 商品主连跨源小样本证据摘要

观察：2026-12-26T14:50:56Z–14:57:40Z（VM 出口，AKShare
1.20.81）+ PC 出口东财补探 14:56:52Z。协议：低频、间隔
≥3.5s、失败即停不重试、不绕限流。available_at=观察时间
（FIRST_OBSERVED），不倒填。本目录只存计数/哈希/分类，
不转载完整上游行情。

结果：

- 新浪主力连续 futures_main_sina：3/3 OK。AU0/RB0/CU0 各
  78 行（2026-09-01→2026-12-25），OHLC/结算价粒度与品种
  tick 量级一致（AU 0.02、RB 1、CU 10，936 格全为 tick
  整数倍；量级观察，非单位声明）。
- 上期所官方日数据 futures_daily_shfe：2/2 OK
  （20261224/20261225，各 312 合约行）。
- 逐格对账（新浪主连 vs 上期所最大持仓量合约，2 日×3 品种，
  容差=tick）：AU2702/RB2705/CU2702 两日不变，OHLC 24 格
  全 EXACT、结算价 6/6 EXACT、持仓量 6/6 EXACT、成交量
  5/6 EXACT（AU 2026-12-25 差 1：新浪 148283 vs 上期所
  148284，时点/修订未解，如实保留）。三对均
  PENDING_VERIFICATION，blockers=BASIS_MISMATCH /
  ROLLOVER_EVIDENCE_MISSING / INDEPENDENCE_UNKNOWN /
  VOLUME_UNIT_UNVERIFIED / AMOUNT_UNIT_UNVERIFIED /
  OPEN_INTEREST_UNIT_UNVERIFIED。
- 东财 futures_hist_em：**BLOCKED 双出口**。VM 先因 symbol
  格式（AU0 形式 KeyError 'AU'，须中文名如沪金主连），改
  中文名后 futsse-static 主机代理断连；PC 出口 one-off
  容器（无 DB、运行 api 未重启）push2 限流。均失败即停、
  未重试，未取得东财数值对。

口径：新浪 MAIN_CONTRACT_SPLICED（主力拼接，换月规则与
逐日合约身份未披露；本样本两日身份由官方最大持仓量合约
逐格全等证得，仅限样本日）vs 上期所 SINGLE_CONTRACT
（官方逐合约）vs 东财 MAIN_CONTRACT_ADJUSTED（akshare
源码 fqt=1）。拼接序列永不作单合约历史（C08 换月证据
BLOCKED 不变）。

量纲（未核实，如实 UNKNOWN）：三接口 docstring/源码均无
价/量/额/持仓单位声明。价量级 AU 元/克样、RB/CU 元/吨样；
上期所 turnover 量级与万元样相容（量×结算×合约乘数量级
比 ≈1e4）。量级相容永不自动升级，量/额/持仓不参与比较，
记 UNRESOLVED。

判定：独立性 UNKNOWN（新浪为交易所行情转载，全等只证
转载保真与样本日合约身份，不证独立生产）、授权三方
UNVERIFIED、修订政策 UNKNOWN，VERIFIED=0，
formal_use_allowed=false。商品业务库 0 行未写，探针数据
未入库、未扩大采集。原始响应 CSV SHA256 见
commodity-cross-source-result.json calls[]。
