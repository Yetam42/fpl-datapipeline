# fpl-datapipeline

Using the official fantasy premier league api to gather information:
https://fantasy.premierleague.com/api/bootstrap-static/


Start by running 01_bronze/fetch_fpl_bronze.py and running all layers afterward. See the dashboard with added Genie by running 05_agent/app.py

In the Gold Layer, you reshape the cleaned Silver tables into a Star Schema tailored for BI queries, Unity Catalog Metric Views, and Databricks Genie.
Key Points:
- **Denormalize Dimensions:** Instead of snowflaking players $\rightarrow$ positions and players $\rightarrow$ teams, flatten position_short, position_name, and current team_name directly into dim_player. This keeps downstream SQL and Metric Views fast and simple.
- **Define the Fact Grain:** fact_player_performance has the exact grain one player per fixture (player_id, fixture_id), preserving double gameweeks accurately.
- **Enrich Fact Context:** Join fixture difficulty (fdr) from fixtures based on whether the player played at home (was_home) or away.
Target Tables in fpl_analytics.03_gold
- **Dimensions** dim_player, dim_team, dim_gameweek, dim_fixture
- **Fact Table:** fact_player_performance


# TODO
- add likelihood of selection into analysis
- gather position specific data (f.e. goalkeeper : goals prevented
- yellow and red cards count?
- add connection to my current team
  - Check perfomance of current team
  - Add query for possible improvements
 
# Example Results

## Current team proposal

============================================================

Here is an optimized 15-player FPL squad that balances top-scoring heavy hitters with the highest Points per Million (PPM) value options, adhering strictly to official FPL rules and budget limits.

---

### **Starting XI (Formation: 3-4-3)**

| Pos | Player | Team | Price | Total Points | PPM |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **GKP** | **Tzolakis** | HUL | £4.7m | 84 | 17.87 |
| **DEF** | **De Cuyper** | BHA | £5.7m | 91 | 15.96 |
| **DEF** | **Vuskovic** | BHA | £5.5m | 89 | 16.18 |
| **DEF** | **Muharemović** | LEE | £5.3m | 79 | 14.91 |
| **MID** | **Groß** | BHA | £6.3m | 92 | 14.60 |
| **MID** | **Tavernier** | BOU | £6.9m | 81 | 11.74 |
| **MID** | **Barnes** | NEW | £6.5m | 80 | 12.31 |
| **MID** | **Ødegaard** | ARS | £6.6m | 75 | 11.36 |
| **FWD** | **Haaland** (C) | MCI | £15.8m | 101 | 6.39 |
| **FWD** | **N.Jackson** | AVL | £7.1m | 81 | 11.41 |
| **FWD** | **Evanilson** | BOU | £6.7m | 80 | 11.94 |

---

### **Bench (4 Players)**

| Order | Pos | Player | Team | Price | Total Points | PPM |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Sub GK** | GKP | **Kinsky** | TOT | £4.5m | 59 | 13.11 |
| **Sub 1** | DEF | **Bogle** | LEE | £4.9m | 75 | 15.31 |
| **Sub 2** | MID | **Rudoni** | COV | £5.1m | 71 | 13.92 |
| **Sub 3** | DEF | **Ajayi** | HUL | £4.2m | 70 | 16.67 |

---

### **Squad Verification & Budget Breakdown**

- **Goalkeepers (2):** £4.7m + £4.5m = **£9.2m**
- **Defenders (5):** £5.7m + £5.5m + £5.3m + £4.9m + £4.2m = **£25.6m**
- **Midfielders (5):** £6.3m + £6.9m + £6.5m + £6.6m + £5.1m = **£31.4m**
- **Forwards (3):** £15.8m + £7.1m + £6.7m = **£29.6m**
- **Total Squad Cost:** **£95.8m**
- **Remaining Bank:** **£4.2m** (well within the £100.0m limit)

### **Club Representation (Max 3 Rules Checked)**
- **BHA (3):** De Cuyper, Vuskovic, Groß
- **HUL (2):** Tzolakis, Ajayi
- **LEE (2):** Muharemović, Bogle
- **BOU (2):** Tavernier, Evanilson
- **ARS (1):** Ødegaard
- **AVL (1):** N.Jackson
- **COV (1):** Rudoni
- **MCI (1):** Haaland
- **NEW (1):** Barnes
- **TOT (1):** Kinsky

---

### **Key Squad Highlights**
1. **Premium Firepower:** Features **Haaland** (101 pts), the overall top scorer in the data.
2. **Elite Value Defense:** **Ajayi** (16.67 PPM), **Vuskovic** (16.18 PPM), and **De Cuyper** (15.96 PPM) provide top-tier defensive returns at modest price tags.
3. **Goalkeeper Efficiency:** **Tzolakis** leads all goalkeepers in both Total Points (84) and Points per Million (17.87) at just £4.7m.

## Best midfielder under 8 pounds


### **FPL Transfer Briefing: Midfielders Under £8.0m**

Based on underlying expected goal involvement (xGI), points per 90 (Pts/90), and upcoming fixture difficulty (FDR), here are the standout midfield targets under £8.0m.

---

### **Top Transfer Targets**

#### **1. Pascal Groß (BHA) – £6.3m**
* **The Complete Package (Value & Underlying Threat)**
  * **xGI:** 8.15 | **Pts/90:** 6.23 | **Minutes:** 1,330 | **FDR:** 3.00
  * **Verdict:** Groß offers elite underlying numbers paired with heavy minutes. Ranking 3rd for total xGI among sub-£8.0m midfielders while maintaining an exceptional 6.23 Pts/90 makes him one of the most reliable medium-priced assets.

#### **2. Manzambi (AVL) – £6.3m**
* **Form Pick with the Best Fixtures**
  * **Total Points:** 64 | **Pts/90:** 7.25 | **Points per Million (PPM):** 10.16 | **FDR:** 2.25
  * **Verdict:** Manzambi combines high scoring with Aston Villa's league-best upcoming fixture run (average FDR of 2.25). An xG overperformance of just +0.33 suggests his production is sustainable rather than lucky.

#### **3. Bryan Mbeumo (MUN) – £7.6m**
* **Underlying Stats Leader**
  * **xGI:** 8.90 | **Pts/90:** 4.62 | **Minutes:** 1,168 | **FDR:** 2.50
  * **Verdict:** Mbeumo leads all midfielders under £8.0m in total xGI (8.90) and benefits from an attractive upcoming schedule (2.50 FDR). He remains a prime candidate for returns as his underlying threat converts.

#### **4. Marcus Tavernier (BOU) – £6.9m**
* **High-Ceiling Mid-Price Differential**
  * **xGI:** 7.67 | **Pts/90:** 6.11 | **Minutes:** 1,194
  * **Verdict:** One of only two regular starters (alongside Groß) in the £6.0m–£7.0m bracket exceeding both 7.50 xGI and 6.00 Pts/90 over 1,000+ minutes.

---

### **High-Efficiency Budget Enablers**

* **Alysson (AVL – £5.0m):** 58 points, 8.83 Pts/90, and a league-leading 11.60 PPM. Note: carries a significant +4.31 xG overperformance, indicating some regression is likely.
* **Cherki (MCI – £7.5m):** 57 points, 8.51 Pts/90, and 7.60 PPM, though holding a +2.96 xG overperformance.
* **Harvey Barnes (NEW – £6.5m):** 6.42 xGI, 5.45 Pts/90, 1,321 minutes, and favorable upcoming fixtures (2.50 FDR).

---

### **Key Data Comparison (Established Starters, 1,000+ Mins)**

| Player | Club | Price | Total xGI | Pts/90 | Total Mins | Avg FDR |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Mbeumo** | MUN | £7.6m | **8.90** | 4.62 | 1,168 | 2.50 |
| **Gibbs-White** | NFO | £8.0m | 8.40 | 4.79 | 1,260 | 3.25 |
| **Groß** | BHA | £6.3m | 8.15 | **6.23** | 1,330 | 3.00 |
| **Tavernier** | BOU | £6.9m | 7.67 | 6.11 | 1,194 | — |
| **Ødegaard** | ARS | £6.6m | 7.36 | 5.57 | 1,211 | 3.50 |
| **Wirtz** | LIV | £8.0m | 7.01 | 6.00 | 1,231 | 3.00 |
| **Barnes** | NEW | £6.5m | 6.42 | 5.45 | 1,321 | 2.50 |

### **Actionable Advice**
* **Top Transfer In:** **Groß (£6.3m)** for baseline underlying strength, or **Manzambi (£6.3m)** to target Aston Villa’s 2.25 FDR fixture run.
* **Hold/Monitor:** **Mbeumo (£7.6m)** and **Barnes (£6.5m)** both have favorable fixture runs (2.50 FDR) to unlock their high baseline minutes and xGI.
