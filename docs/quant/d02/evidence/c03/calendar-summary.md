# C03 日历域对账（2026，BSE / NASDAQ）

只读对账，未改仓库、未提交。机器结果见 `result.json`，新浪原始响应存 `sina_raw.txt`（含 SHA256 于 result.json）。

## 证据与等级

| 来源 | 内容 | 等级 |
|---|---|---|
| `docs/quant/d02/evidence/bse-2026-notice-200027428.txt` | 北证公告〔2025〕58号转录（2025-12-22） | TRANSCRIPTION（官方公告转录，原文不在仓内，非 VERIFIED） |
| `docs/quant/d02/evidence/nasdaq-2026-holiday-schedule.txt` | Nasdaq 官网 2026 假日表转录 | TRANSCRIPTION（同上，非 VERIFIED） |
| 新浪日历 | AKShare 1.20.81 `calendar_trade_date_hist_sina`（由 `tool_trade_date_hist_sina` 改名，renames.json 可证），单次 GET `https://finance.sina.com.cn/realstock/company/klc_td_sh.txt`，无重试 | THIRD_PARTY / `sina_calendar_unverified`；A股（上海）统一交易日清单，非 BSE 专属 |

注：VM 未预装 akshare；以 `--no-deps` 装入 `/tmp/c03-cal/pylibs` 并按其源码原样复刻解码（`hk_js_decode` + MiniRacer），上游请求与该函数完全一致，仅 1 次。未重复访问任何交易所官网。

## BSE 2026

转录解析：7 个节假日休市段——元旦 01-01~01-03、春节 02-15~02-23、清明 04-04~04-06、劳动节 05-01~05-05、端午 06-19~06-21、中秋 09-25~09-27、国庆 10-01~10-07；明示周末休市 01-04、02-14、02-28、05-09、09-20、10-10（无调休开市）；无提前收盘。转录内 27 处星期标注与 2026 实际星期全部相符（mismatch=0）。标题为「部分节假日」，但已列全 2026 七个全国节假日块。

全年人推导口径（派生，非逐日明示）：周末休 + 节假日段休 + 其余工作日开 → 开市 242 天 / 休市 123 天。

与新浪逐日对账（新浪覆盖 1990-12-19 ~ 2026-12-31，2026 开市 242 天）：

- **一致 365 / 冲突 0 / 缺失 0**（2026 全年 365 天均在新浪覆盖内）
- 冲突日期清单：无

口径差异如实记录：新浪是 A股（上海）统一日历，仓库 `SinaCalendarAdapter` 仅支持 SSE、对 BSE 明确 BLOCKED。本次一致是跨市场佐证（BSE 与沪市 2026 休市安排逐日相同），不构成 BSE 权威证据；若未来出现冲突，仅凭这两源无法裁定是 BSE/SSE 口径差还是转录/第三方错误。

## NASDAQ 2026

无新浪对应源 → **无第二源**，仅转录自洽检查，不访问交易所官网。

转录解析：休市 10 天——01-01 New Year's、01-19 MLK、02-16 Presidents、04-03 Good Friday、05-25 Memorial、06-19 Juneteenth、07-03 Independence Day (Observed)、09-07 Labor、11-26 Thanksgiving、12-25 Christmas；提前收盘 13:00 共 2 天——11-27、12-24。推导开市 251 天（261 个工作日 − 10，含 2 个提前收盘日）。

自洽检查（12/12 通过，冲突 0）：

- 12 个日期均为工作日，无周末休市/提前收盘的逻辑错误；
- 9 个联邦假日与规则日期全符（MLK=1月第3个周一、Presidents=2月第3个周一、Memorial=5月最后一个周一、Labor=9月第1个周一、Thanksgiving=11月第4个周四等）；
- 07-04 为周六 → 07-03 周五 Observed 休市，逻辑正确；
- Good Friday 04-03 非联邦假日，2026 复活节为 04-05（周日），前推周五相符；
- Columbus Day 10-12、Veterans Day 11-11 为联邦假日但股市照常开市，转录未列，属预期缺席、非缺失。

- **一致（自洽）12 / 冲突 0 / 缺失 UNKNOWN**：无第二源，完整性不可证——若转录漏掉某休市/提前收盘日，本检查无法发现。

## 计数汇总

| 市场 | 一致 | 冲突 | 缺失 | 证据等级 |
|---|---|---|---|---|
| BSE vs 新浪（逐日，365 天） | 365 | 0 | 0 | 转录 vs THIRD_PARTY 佐证，非 VERIFIED |
| NASDAQ（转录自洽，12 条） | 12 | 0 | UNKNOWN（无第二源） | 仅转录，非 VERIFIED |
