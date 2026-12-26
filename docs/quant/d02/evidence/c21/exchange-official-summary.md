# C21 四所官方日数据探针证据摘要

观察：2026-12-26T15:21:05Z–15:26:49Z（VM 出口 + PC 出口
补探 DCE/GFEX），AKShare 1.20.81，间隔 ≥3.5s、失败即停
不重试、不绕反爬/限流。available_at=观察时间
（FIRST_OBSERVED），不倒填。本目录只存计数/哈希/分类，
不转载完整上游行情，探针数据未入库。

- CZCE 官方 futures_daily_czce：2/2 OK（20261224/25，各
  247 合约行）。SR 最大持仓量合约 SR705 两日不变，新浪
  SR0 对账 OHLC 8/8、结算 2/2、量 2/2、持仓 2/2 全 EXACT。
- INE 官方 futures_daily_ine：2/2 OK（各 66 行）。SC2702
  两日不变，新浪 SC0 对账 OHLC 8/8、结算 2/2、持仓 2/2
  EXACT；量差保留（官方−新浪 +2/+5），时点/修订未解。
- GFEX 官方 futures_daily_gfex：VM 超时/空，PC 出口 2/2
  OK（各 55 行）。SI2702 两日不变，新浪 SI0 对账 OHLC
  8/8、结算 2/2、量 2/2、持仓 2/2 全 EXACT。出口敏感
  未解，如实记录。
- DCE 官方 futures_daily_dce：**BLOCKED 双出口**（VM 读
  超时；PC 出口 dce.com.cn 反爬 HTTP 412）。未绕过、未
  重试，无数值样本；新浪 M0 78 行已探但无官方对，不作
  对账宣称。
- 新浪主连 M0/SR0/SC0/SI0 各 78 行
  （2026-09-01→2026-12-25），价/结算 390 格/品种全为
  tick 整数倍（M/SR 1、SC 0.1、SI 5，量级观察非单位
  声明）。

合计对账（3 对×2 日）：OHLC 24/24 EXACT、结算 6/6、
持仓 6/6、量 4/6（SC 量差 2/5 保留）。三对均
PENDING_VERIFICATION，blockers=BASIS_MISMATCH /
ROLLOVER_EVIDENCE_MISSING / INDEPENDENCE_UNKNOWN /
VOLUME_UNIT_UNVERIFIED / AMOUNT_UNIT_UNVERIFIED /
OPEN_INTEREST_UNIT_UNVERIFIED。全等只证新浪转载保真与
样本日主连合约身份，不证独立生产、不升 VERIFIED。

判定：授权四方 UNVERIFIED、独立性 UNKNOWN、修订政策
UNKNOWN、量额持仓单位未声明，VERIFIED=0，
formal_use_allowed=false。四所谱系仅目录登记，未入
业务库、未正式准入，待所有者裁决。
