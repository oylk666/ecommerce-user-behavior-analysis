# 电商用户行为分析

[English](README.md) | 中文

把浏览、加购、收藏、购买的日志变成经得起检验的结论。项目会清洗数据，用 SQL 计算所有指标，只报告通过统计检验的规律，预测接下来谁会购买，最后汇总成一个离线也能打开的交互看板。

## 真实数据验证

[验证报告与复现步骤](validation/README.md) · [真实数据离线看板](validation/dashboard.html) · [逐周回测结果](validation/backtest.json)

全量分析[电子商城公开日志](https://www.kaggle.com/datasets/mkechinov/ecommerce-events-history-in-electronics-store)中的 885,129 条记录，覆盖 407,283 名用户。29 项独立核对全部通过。连续三周按时间回测，选中模型的 **ROC AUC 为 0.839–0.899**，每周均高于简单规则。

末周 1,025 名买家中，127 人在此前 28 天活跃。候选用户中评分前 10% 覆盖了这 127 人的 67.72%，约占全店买家的 8.39%。下方示例使用模拟数据。

![看板首屏：每 1,000 次商品浏览，27 次成交](figures/dashboard-zh.png)

**只想看效果？** 下载 [`docs/index.html`](docs/index.html)，用浏览器打开，不用安装任何东西。

## 快速开始

需要 Python 3.11 或更新的版本。

* **macOS：** 双击 `start.command`。如果被系统拦截，在终端里运行 `bash start.command`。
* **Windows：** 双击 `start.bat`。
* **也可以在终端里运行：**

```bash
python -m venv .venv
source .venv/bin/activate          # Windows：.venv\Scripts\activate
pip install -r requirements.txt
python -m ecom serve               # 在浏览器里打开交互看板
```

看板可以按日期和类目筛选，可以上传自己的 CSV，也可以导出每个用户一行的明细表。上传的文件只留在你的电脑上。

## 它回答什么问题

| 问题 | 方法 | 演示数据上的结果 |
|---|---|---|
| 多少次商品浏览会变成购买？ | 按“用户 × 商品”计算的有序漏斗，7 天窗口 | 2.7%（95% 区间 2.5–2.8%） |
| 用户什么时候买？ | 小时和周末的检验，异常日识别 | 高峰在 20:00–23:00；3 月 6–8 日大促是平时的 2.7 倍 |
| 哪些类目转化好或差？ | 每个类目给出区间，并校正 15 次比较 | 女装是整体的 45%，宠物用品是 2.0 倍 |
| 新用户会回来吗？ | 第 N 天留存、每周分组留存 | 次日 20%，第 7 天 10% |
| 哪些客户最重要？ | RFM 分群，并用之后的订单回测 | 22% 的买家贡献 49% 的销售额 |
| 接下来 7 天谁会买？ | 逻辑回归和梯度提升树，按时间切分 | 近期活跃用户中，得分前 10% 覆盖该组 41% 的买家；简单规则是 37% |

## 结论为什么可信

**每条结论过两道门槛。** 统计上显著（p < 0.01），而且差异够大（至少 20%，周末差异为 10%）。检验过但没发现的规律也会列出来。

**有规律时能找到。** 演示数据是模拟的，埋了哪些规律都写在 [`data/demo_truth.json`](data/demo_truth.json) 里。分析结果与它们对得上：

| 预先埋入 | 分析找到 |
|---|---|
| 3 月 6–8 日大促 | 3 月 6–8 日 |
| 2 月 9–16 日春节低谷 | 2 月 9–16 日 |
| 晚高峰 20:00–23:00 | 20:00–23:00 |
| 周末访问多 25% | 多 21% |
| 女装转化最差，宠物用品最好 | 同样这两个类目 |
| 137,476 行里有 134,423 行有效 | 134,423 行 |

**没有规律时不乱报。** [`data/sample_data.csv`](data/sample_data.csv) 是项目最初的样本，内容是均匀随机数。系统在它上面没有报出任何发现，并且警告 99% 的购买找不到先前的浏览，也判定自己的模型不可用（AUC 0.45）。

**模型评估公平。** 只用过去训练，只在最近一周打一次分，并且和一条不需要模型的简单规则比较。

## 分析自己的数据

```bash
python -m ecom run events.csv      # 在 output/ 里生成 dashboard.html、analysis.json 和 users.csv
```

文件格式会自动识别：

| 格式 | 列 |
|---|---|
| 带表头的 CSV | `user_id`、`item_id`、`behavior_type`、`timestamp`；`category_id` 和 `price` 可选 |
| [淘宝 UserBehavior](https://tianchi.aliyun.com/dataset/649) | 没有表头；行为是 `pv`、`buy`、`cart`、`fav`；Unix 时间戳，换算成北京时间 |
| [REES46 多品类商店](https://www.kaggle.com/datasets/mkechinov/ecommerce-behavior-data-from-multi-category-store) | `event_time`、`event_type`、`product_id`、`price` 等 |

这两份公开数据没有放进仓库，请到发布方下载。导入功能按官方字段说明编写，用同格式的小文件测试过，没有在完整的原始文件上测试。

| 选项 | 作用 |
|---|---|
| `--sample-users 0.02` | 随机保留 2% 的用户，以及他们的全部行为 |
| `--start 2024-01-01 --end 2024-01-31` | 限定日期 |
| `--timezone Asia/Shanghai` | 换算 Unix 或 UTC 时间 |
| `--database output/events.db` | 另存为新的 SQLite 数据库，已有文件不会被覆盖 |

大文件：在 2 核机器上，520 万行淘宝格式数据加 `--sample-users 0.1` 用了 15 秒；不抽样用了 130 秒、3.3 GB 内存。

## 项目结构

```
ecom/            程序：导入、存储、指标、统计、分群、模型、结论、本地服务
  web/           看板（原生 HTML、CSS、JavaScript，图表用 ECharts）
sql/             所有指标的定义，由程序直接执行
data/            演示数据和它的标准答案，以及随机样本
docs/            导出的看板、方法说明
tests/           手算样例、第二套实现、两组对照
ecommerce_analysis.ipynb   一步一步的分析过程（英文）
```

指标口径和统计方法见 [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md)。

## 测试

```bash
pip install -r requirements-dev.txt
pytest
```

70 个测试会用一份小到能手算的日志核对指标，用第二套独立实现核对 SQL，并分别在有规律和没规律的数据上检查结论，还会确认模型看不到未来的数据。在 Python 3.11 和 3.13、pandas 2.2 和 3.0 上测试过。

## 局限

* 演示数据的结果只说明方法有效，不代表真实用户的行为。要得到真实结论，请换成真实日志。
* 结论说的是相关，不是因果。要知道某个改动能不能带来更多订单，需要做实验。
* 数据里的第一次访问不一定是真正的第一次。第一周就出现的用户按老用户处理。
