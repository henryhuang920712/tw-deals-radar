# tw-deals-radar｜小資族單人優惠雷達

專為台灣小資單人族群打造的限時優惠蒐集與過濾雷達。自動彙整 Google 新聞繁中聚合情報與 PTT Lifeismoney 省錢版 `[情報]`，透過可客製化的 YAML 模板：

- **精準濾除非單人友善優惠**：自動過濾「買一送一／買12送12」、「第2件才折」、「家庭餐／多人分享餐」、「整箱囤貨」與抽獎雜訊，並提供**已濾除清單**供透明檢視。
- **複合新聞標題智慧拆解**：先依中文子句與全形空白拆解多品項優惠再逐一評分，避免同一標題裡出現「買一送一」時誤殺單人超值好康（例如保留「全家霜淇淋 29元」、「CoCo珍奶 39元」，只擋掉同標題裡的「買一送一」）。
- **🔥 超值必衝單品基準價表**：特別挑出低於基準好價或深度折扣的單人商品（如全家霜淇淋 ≤ 29元、CoCo 珍珠奶茶 ≤ 39元、UNIQLO 單品 ≤ 290元）。
- **五大連鎖品牌分類**：超商（7-11、全家、萊爾富、OK）、手搖飲與咖啡（CoCo、50嵐、迷客夏、路易莎等）、速食餐飲（麥當勞、肯德基、摩斯、必勝客個人餐等）、超市量販藥妝（全聯、家樂福、屈臣氏、康是美等）、服飾品牌（UNIQLO、GU、NET、無印良品等）。
- **雙模式分析引擎**：預設以零費用「規則＋單品基準價表」執行；若設定 `GEMINI_API_KEY` 或 `OPENAI_API_KEY`，自動升級啟用 LLM 語意精修與小資短評。

---

## 本機執行與預覽

需要 Python 3.11 以上環境：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# 1. 執行測試
pytest -v

# 2. 抓取即時情報並產生儀表板資料（免費規則模式）
python -m tw_deals_radar.cli run --template templates/solo-saver.yaml --output web/data/deals.json --llm off

# 3. 啟動本機預覽伺服器（僅綁定 127.0.0.1）
python -m tw_deals_radar.cli serve --dir web --port 8000
```

接著於瀏覽器開啟 `http://127.0.0.1:8000`。

---

## 客製「小資族單人」模板

所有品牌清單、排除正則、單筆預算上限與超值門檻都定義在 [`templates/solo-saver.yaml`](templates/solo-saver.yaml)：

- **放寬或嚴格過濾超商寄杯買一送一**：調整 `solo_filter.allow_storable_bogo`（預設 `false` 嚴格過濾）。
- **調整單品「超值必衝」門檻**：在 `super_deal_benchmarks` 中新增或修改品項的 `regular_price` 與 `super_price`。
- **調整單人預算上限**：修改 `solo_filter.max_single_spend_twd` 各品類金額。

---

## 部署至 GitHub Pages（每日自動更新）

1. 將專案推送至 GitHub `main` 分支。
2. 前往 GitHub Repository 的 **Settings → Pages → Build and deployment**，將 **Source** 選為 **GitHub Actions**。
3. （選用）若想啟用 AI 語意精修，可至 **Settings → Secrets and variables → Actions** 新增 `GEMINI_API_KEY` 或 `OPENAI_API_KEY`（未設定時自動以純規則模式運作）。
4. 可於 **Actions** 分頁手動觸發 **Daily Taiwan Solo Deals Radar** 立即發布，之後系統會在每天台灣時間 08:00 與 17:00 自動更新上線。
