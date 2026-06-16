# E-commerce User Behavior Data Analysis

## Project Overview

This project analyzes e-commerce user behavior data to understand browsing, cart, favorite, and purchase patterns. The goal is to identify user activity trends and provide basic business insights.

## Tech Stack

- Python
- Pandas
- Matplotlib
- SQLite
- Jupyter Notebook

## Analysis Tasks

- Data cleaning and preprocessing
- User behavior count analysis
- Hourly and daily purchase trend analysis
- Top product category analysis
- Conversion funnel analysis: view → cart → purchase

## Project Structure

```
ecommerce-user-behavior-analysis/
├── README.md
├── requirements.txt
├── ecommerce_analysis.ipynb
├── data/
│   └── sample_data.csv
├── sql/
│   └── analysis_queries.sql
└── figures/
    ├── behavior_distribution.png
    ├── hourly_purchase_trend.png
    ├── top_categories.png
    └── conversion_funnel.png
```

## How to Run

```bash
cd ecommerce-user-behavior-analysis
python -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
jupyter notebook ecommerce_analysis.ipynb
```

Run all cells in the notebook. Charts will be saved to `figures/`.

## Dataset

The sample dataset (`data/sample_data.csv`) contains synthetic e-commerce user behavior records with fields:

| Field | Description |
|-------|-------------|
| user_id | User identifier |
| item_id | Product identifier |
| category_id | Product category |
| behavior_type | view / cart / favorite / purchase |
| timestamp | Event time |

> Note: This is a synthetic dataset for learning and portfolio demonstration.

## Key Findings (Sample Dataset)

- **7,980** clean behavior records from **500** unique users.
- Purchase behavior shows clear hourly patterns (peak hours visible in `figures/hourly_purchase_trend.png`).
- Top categories are concentrated in a few `category_id` groups (see `figures/top_categories.png`).
- View → purchase unique-user conversion is about **65.6%** on this synthetic dataset; cart and favorite stages show drop-off in the funnel chart.

## What I Learned

This project improved my ability to clean data, write SQL queries, visualize trends, and extract business insights from raw user behavior data.
