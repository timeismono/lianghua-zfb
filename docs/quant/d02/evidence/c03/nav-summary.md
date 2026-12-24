# C03 基金净值双源小样本采集 — summary

- 生成时间（UTC）：2026-12-24T13:48:57.047609Z
- 范围：110011 / 110020 / 160119 / 118001 / 008969，最近20披露日（两源日期并集最近20个 nav_date，日期相等才比较）
- 源A：东方财富 pingzhongdata（AKShare `fund_open_fund_info_em` 等价接口；VM 未安装 akshare==1.20.81，直连其东财上游，每只1次、间隔≥3.5s，5/5 成功）证据等级 THIRD_PARTY_AGGREGATOR
- 源B：管理人官网（易方达官方CDN净值序列 / 睿远官网净值表接口 / 南方 BLOCKED）
- 容差：diff=0 EXACT；0<diff≤0.00005 WITHIN_PRECISION；diff>0.00005 CONFLICT
- available_at = 观察时间（UTC），不倒填；真实披露时刻未知

## 总计数（100 格 = 5只×20日）

- EXACT 79，WITHIN_PRECISION 0，CONFLICT 0，MISSING_A 1，MISSING_B 20；实际可比 79 格

## 110011 易方达优质精选混合(QDII)A（易方达基金管理有限公司）

- 窗口 2026-11-27 ~ 2026-12-24；EXACT 20 / WITHIN_PRECISION 0 / CONFLICT 0 / MISSING_A 0 / MISSING_B 0
- 源A https://fund.eastmoney.com/pingzhongdata/110011.js 观察 2026-12-24T13:12:44.228392Z 最新净值日 2026-12-24 sha256 16363ee58d53ef9e…
- 源B [MANAGER_OFFICIAL_CDN] https://cdn.efunds.com.cn/market/2.0/110011_1y.js 观察 2026-12-24T13:25:08Z sha256 df7d7f0237abc543…
  - 官网基金页引用的官方CDN净值序列（日期_累计收益_单位净值_累计净值_日涨跌%）；官网净值API api.efunds.com.cn/xcowch/front/fund/nav 三只均25s超时0字节，未重试。110011官网基金页净值表（2026-12-24T13:13:37Z抓取）近10日与CDN逐日一致。

| nav_date | 源A单位净值 | 源B单位净值 | abs_diff | verdict |
|---|---|---|---|---|
| 2026-11-27 | 4.002 | 4.0020 | 0 | EXACT |
| 2026-11-30 | 4.0281 | 4.0281 | 0 | EXACT |
| 2026-12-01 | 4.0276 | 4.0276 | 0 | EXACT |
| 2026-12-02 | 4.0362 | 4.0362 | 0 | EXACT |
| 2026-12-03 | 4.0339 | 4.0339 | 0 | EXACT |
| 2026-12-04 | 4.0524 | 4.0524 | 0 | EXACT |
| 2026-12-07 | 4.1365 | 4.1365 | 0 | EXACT |
| 2026-12-08 | 4.1123 | 4.1123 | 0 | EXACT |
| 2026-12-09 | 4.1158 | 4.1158 | 0 | EXACT |
| 2026-12-10 | 4.1627 | 4.1627 | 0 | EXACT |
| 2026-12-11 | 4.1487 | 4.1487 | 0 | EXACT |
| 2026-12-14 | 4.1661 | 4.1661 | 0 | EXACT |
| 2026-12-15 | 4.1556 | 4.1556 | 0 | EXACT |
| 2026-12-16 | 4.1159 | 4.1159 | 0 | EXACT |
| 2026-12-17 | 4.092 | 4.0920 | 0 | EXACT |
| 2026-12-18 | 4.1076 | 4.1076 | 0 | EXACT |
| 2026-12-21 | 4.0938 | 4.0938 | 0 | EXACT |
| 2026-12-22 | 4.137 | 4.1370 | 0 | EXACT |
| 2026-12-23 | 4.1761 | 4.1761 | 0 | EXACT |
| 2026-12-24 | 4.1562 | 4.1562 | 0 | EXACT |

## 110020 易方达沪深300ETF联接A（易方达基金管理有限公司）

- 窗口 2026-11-27 ~ 2026-12-24；EXACT 20 / WITHIN_PRECISION 0 / CONFLICT 0 / MISSING_A 0 / MISSING_B 0
- 源A https://fund.eastmoney.com/pingzhongdata/110020.js 观察 2026-12-24T13:12:49.110507Z 最新净值日 2026-12-24 sha256 1d5467469fc3183d…
- 源B [MANAGER_OFFICIAL_CDN] https://cdn.efunds.com.cn/market/2.0/110020_1y.js 观察 2026-12-24T13:25:18Z sha256 a8d6af57a20d5966…
  - 官网基金页引用的官方CDN净值序列（日期_累计收益_单位净值_累计净值_日涨跌%）；官网净值API api.efunds.com.cn/xcowch/front/fund/nav 三只均25s超时0字节，未重试。110011官网基金页净值表（2026-12-24T13:13:37Z抓取）近10日与CDN逐日一致。

| nav_date | 源A单位净值 | 源B单位净值 | abs_diff | verdict |
|---|---|---|---|---|
| 2026-11-27 | 1.6849 | 1.6849 | 0 | EXACT |
| 2026-11-30 | 1.7049 | 1.7049 | 0 | EXACT |
| 2026-12-01 | 1.6924 | 1.6924 | 0 | EXACT |
| 2026-12-02 | 1.69 | 1.6900 | 0 | EXACT |
| 2026-12-03 | 1.6837 | 1.6837 | 0 | EXACT |
| 2026-12-04 | 1.6623 | 1.6623 | 0 | EXACT |
| 2026-12-07 | 1.6576 | 1.6576 | 0 | EXACT |
| 2026-12-08 | 1.6657 | 1.6657 | 0 | EXACT |
| 2026-12-09 | 1.6588 | 1.6588 | 0 | EXACT |
| 2026-12-10 | 1.6672 | 1.6672 | 0 | EXACT |
| 2026-12-11 | 1.6556 | 1.6556 | 0 | EXACT |
| 2026-12-14 | 1.659 | 1.6590 | 0 | EXACT |
| 2026-12-15 | 1.6564 | 1.6564 | 0 | EXACT |
| 2026-12-16 | 1.6581 | 1.6581 | 0 | EXACT |
| 2026-12-17 | 1.657 | 1.6570 | 0 | EXACT |
| 2026-12-18 | 1.6574 | 1.6574 | 0 | EXACT |
| 2026-12-21 | 1.6565 | 1.6565 | 0 | EXACT |
| 2026-12-22 | 1.6442 | 1.6442 | 0 | EXACT |
| 2026-12-23 | 1.6337 | 1.6337 | 0 | EXACT |
| 2026-12-24 | 1.6335 | 1.6335 | 0 | EXACT |

## 160119 南方中证500ETF联接(LOF)A（南方基金管理股份有限公司）

- 窗口 2026-11-26 ~ 2026-12-23；EXACT 0 / WITHIN_PRECISION 0 / CONFLICT 0 / MISSING_A 0 / MISSING_B 20
- 源A https://fund.eastmoney.com/pingzhongdata/160119.js 观察 2026-12-24T13:12:53.289988Z 最新净值日 2026-12-23 sha256 47b59f7e9426b154…
- 源B BLOCKED（https://www.nffund.com/new/personal-financing/detail.html?fundCode=160119）：未绕验证码/限流；官网首页与详情页shell可达（200），净值数据接口不可用，如实BLOCKED。
  - 2026-12-24T13:26:23Z POST fundCode=160119&curPage=1&pageSize=25 https://www.nffund.com/nfwebApi/fund/newValueList → curl 25s超时0字节；requests POST 2026-12-24T13:37:31Z ReadTimeout(20s)
  - 2026-12-24T13:36:32Z GET（官网历史净值下载） https://www.nffund.com/nfwebApi/fund/historyNewValue?startDate=2026-11-20&endDate=2026-12-24&fundCode=160119 → HTTP200 application/vnd.ms-excel，但XLS在4096字节处截断（curl/requests/identity/Range/southernfund.com域名均一致），不可解析
  - 2026-12-24T13:37:22Z GET https://www.nffund.com/nfwebApi/fund/newValueList?fundCode=160119&curPage=1&pageSize=25 → HTTP200 {code:ETS-5BP99999,message:系统异常}，该接口须POST

| nav_date | 源A单位净值 | 源B单位净值 | abs_diff | verdict |
|---|---|---|---|---|
| 2026-11-26 | 1.6959 | — | — | MISSING_B |
| 2026-11-27 | 1.8199 | — | — | MISSING_B |
| 2026-11-30 | 1.8907 | — | — | MISSING_B |
| 2026-12-01 | 1.87 | — | — | MISSING_B |
| 2026-12-02 | 1.8905 | — | — | MISSING_B |
| 2026-12-03 | 1.8965 | — | — | MISSING_B |
| 2026-12-04 | 1.8474 | — | — | MISSING_B |
| 2026-12-07 | 1.8308 | — | — | MISSING_B |
| 2026-12-08 | 1.8766 | — | — | MISSING_B |
| 2026-12-09 | 1.8689 | — | — | MISSING_B |
| 2026-12-10 | 1.8872 | — | — | MISSING_B |
| 2026-12-11 | 1.8693 | — | — | MISSING_B |
| 2026-12-14 | 1.8776 | — | — | MISSING_B |
| 2026-12-15 | 1.8875 | — | — | MISSING_B |
| 2026-12-16 | 1.8892 | — | — | MISSING_B |
| 2026-12-17 | 1.8822 | — | — | MISSING_B |
| 2026-12-18 | 1.8661 | — | — | MISSING_B |
| 2026-12-21 | 1.8923 | — | — | MISSING_B |
| 2026-12-22 | 1.8684 | — | — | MISSING_B |
| 2026-12-23 | 1.8384 | — | — | MISSING_B |

## 118001 易方达亚洲精选股票(QDII)A（易方达基金管理有限公司）

- 窗口 2026-11-26 ~ 2026-12-23；EXACT 20 / WITHIN_PRECISION 0 / CONFLICT 0 / MISSING_A 0 / MISSING_B 0
- 源A https://fund.eastmoney.com/pingzhongdata/118001.js 观察 2026-12-24T13:12:57.666248Z 最新净值日 2026-12-23 sha256 4e5a9a0db6df3e8d…
- 源B [MANAGER_OFFICIAL_CDN] https://cdn.efunds.com.cn/market/2.0/118001_1y.js 观察 2026-12-24T13:25:24Z sha256 c7b9988170bb10eb…
  - 官网基金页引用的官方CDN净值序列（日期_累计收益_单位净值_累计净值_日涨跌%）；官网净值API api.efunds.com.cn/xcowch/front/fund/nav 三只均25s超时0字节，未重试。110011官网基金页净值表（2026-12-24T13:13:37Z抓取）近10日与CDN逐日一致。

| nav_date | 源A单位净值 | 源B单位净值 | abs_diff | verdict |
|---|---|---|---|---|
| 2026-11-26 | 1.298 | 1.2980 | 0 | EXACT |
| 2026-11-27 | 1.336 | 1.3360 | 0 | EXACT |
| 2026-11-30 | 1.387 | 1.3870 | 0 | EXACT |
| 2026-12-01 | 1.404 | 1.4040 | 0 | EXACT |
| 2026-12-02 | 1.401 | 1.4010 | 0 | EXACT |
| 2026-12-03 | 1.421 | 1.4210 | 0 | EXACT |
| 2026-12-04 | 1.373 | 1.3730 | 0 | EXACT |
| 2026-12-07 | 1.366 | 1.3660 | 0 | EXACT |
| 2026-12-08 | 1.375 | 1.3750 | 0 | EXACT |
| 2026-12-09 | 1.37 | 1.3700 | 0 | EXACT |
| 2026-12-10 | 1.357 | 1.3570 | 0 | EXACT |
| 2026-12-11 | 1.334 | 1.3340 | 0 | EXACT |
| 2026-12-14 | 1.33 | 1.3300 | 0 | EXACT |
| 2026-12-15 | 1.308 | 1.3080 | 0 | EXACT |
| 2026-12-16 | 1.324 | 1.3240 | 0 | EXACT |
| 2026-12-17 | 1.362 | 1.3620 | 0 | EXACT |
| 2026-12-18 | 1.367 | 1.3670 | 0 | EXACT |
| 2026-12-21 | 1.385 | 1.3850 | 0 | EXACT |
| 2026-12-22 | 1.357 | 1.3570 | 0 | EXACT |
| 2026-12-23 | 1.367 | 1.3670 | 0 | EXACT |

## 008969 睿远均衡价值三年持有混合A（睿远基金管理有限公司）

- 窗口 2026-11-27 ~ 2026-12-24；EXACT 19 / WITHIN_PRECISION 0 / CONFLICT 0 / MISSING_A 1 / MISSING_B 0
- 源A https://fund.eastmoney.com/pingzhongdata/008969.js 观察 2026-12-24T13:13:09.461543Z 最新净值日 2026-12-23 sha256 0cf3903cae1821ff…
- 源B [MANAGER_OFFICIAL_SITE_API] https://www.foresightfund.com/common-web/chart/fundnettable/getFundNetTableJson?fundcode=008969&from=2026-11-20&to=2026-12-24&pages=1-25&siteId=53caa63a917043aa9b3ac92b20d5540a 观察 2026-12-24T13:48:35Z sha256 586dac90e19db1d9…
  - 官网基金页历史净值表接口（GET）；B已披露2026-12-24净值，A观察时（13:12Z）最新为2026-12-23，属披露时滞/观察时点差，非数值冲突。

| nav_date | 源A单位净值 | 源B单位净值 | abs_diff | verdict |
|---|---|---|---|---|
| 2026-11-27 | 1.4829 | 1.4829 | 0 | EXACT |
| 2026-11-30 | 1.4961 | 1.4961 | 0 | EXACT |
| 2026-12-01 | 1.4906 | 1.4906 | 0 | EXACT |
| 2026-12-02 | 1.4813 | 1.4813 | 0 | EXACT |
| 2026-12-03 | 1.4756 | 1.4756 | 0 | EXACT |
| 2026-12-04 | 1.4597 | 1.4597 | 0 | EXACT |
| 2026-12-07 | 1.4734 | 1.4734 | 0 | EXACT |
| 2026-12-08 | 1.4843 | 1.4843 | 0 | EXACT |
| 2026-12-09 | 1.47 | 1.4700 | 0 | EXACT |
| 2026-12-10 | 1.4781 | 1.4781 | 0 | EXACT |
| 2026-12-11 | 1.476 | 1.4760 | 0 | EXACT |
| 2026-12-14 | 1.4825 | 1.4825 | 0 | EXACT |
| 2026-12-15 | 1.4782 | 1.4782 | 0 | EXACT |
| 2026-12-16 | 1.4754 | 1.4754 | 0 | EXACT |
| 2026-12-17 | 1.4734 | 1.4734 | 0 | EXACT |
| 2026-12-18 | 1.4728 | 1.4728 | 0 | EXACT |
| 2026-12-21 | 1.4803 | 1.4803 | 0 | EXACT |
| 2026-12-22 | 1.4794 | 1.4794 | 0 | EXACT |
| 2026-12-23 | 1.4881 | 1.4881 | 0 | EXACT |
| 2026-12-24 | — | 1.4940 | — | MISSING_A |

## 说明

- 008969 源B 已披露 2026-12-24（1.4940），源A 观察时最新 2026-12-23，记 MISSING_A（披露时滞/观察时点差），非冲突。
- 160119 源B 南方官网净值接口不可用（POST 超时、XLS 下载 4096 字节截断），20 格 MISSING_B，未用第三方数据冒充官网。
- 易方达官网净值 API（api.efunds.com.cn）三只均超时，改用官网基金页引用的官方 CDN 净值序列；110011 官网页净值表近10日与 CDN 逐日一致作旁证。
- 本次仅采集证据至 /tmp/c03-nav，未改仓库、未提交、未写业务库；不构成 VERIFIED 授予。
