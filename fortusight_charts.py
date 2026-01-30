"""
Fortusight Chart Generation Module
===================================

https://fortusight.ai | https://fortusight.ai/app

Professional chart generation for Fortusight research data. Creates beautiful
visualizations for Substack blog posts including:

- Scenario comparison charts (DCF valuation)
- Historical financials (revenue, income, EPS)
- Performance metrics (margins, ROIC)
- Balance sheet analysis (debt, cash, buybacks)
- Dividend sustainability analysis

Charts are designed to support investment narratives and help readers
visualize the data behind Fortusight's research.

Fortusight provides institutional-quality stock analysis:
- Moat Analysis - Competitive advantages like Buffett looks for
- Management Scoring - Leadership quality and capital allocation
- DCF Valuation - Bear/base/bull scenarios with clear targets
- Risk Assessment - Red flags before they hurt you

FREE for Magnificent 7: AAPL, MSFT, GOOGL, AMZN, META, NVDA, TSLA
Start your free research at: https://fortusight.ai/app
"""

import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, TYPE_CHECKING

import httpx
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from openai import OpenAI

if TYPE_CHECKING:
    from substack_generator import TickerData


# =============================================================================
# Fortusight Chart Configuration
# =============================================================================
# 
# Charts are generated using data from FMP (Financial Modeling Prep) and
# Fortusight's DCF models. The AI selects which charts best support the
# investment narrative for each article.
# =============================================================================

# Use FMP_KEY (same as fortusight app) or fall back to FMP_API_KEY
FMP_KEY = os.environ.get('FMP_KEY') or os.environ.get('FMP_API_KEY')

# Complete catalog of available charts with metadata for o3 selection
# Each chart is designed to visualize a specific aspect of Fortusight's research
AVAILABLE_CHARTS = {
    # Scenario & Valuation Charts (from Fortusight's DCF models)
    'scenario_comparison': {
        'name': 'Scenario Comparison (10-Year Investment Growth)',
        'category': 'valuation',
        'description': 'Shows how $10,000 would grow over 10 years under Bear, Base, and Bull scenarios vs Treasury bonds.',
        'best_for': 'Valuation discussions, expected returns, risk/reward visualization',
        'data_source': 'dcf_results'
    },
    'eps_projections': {
        'name': 'EPS Projections by Scenario',
        'category': 'valuation',
        'description': 'Projected earnings per share over 10 years across all scenarios.',
        'best_for': 'Earnings growth stories, scenario analysis, future profitability',
        'data_source': 'dcf_results'
    },
    
    # Historical Performance Charts (from Financials tab)
    'historical_price': {
        'name': 'Historical Stock Price',
        'category': 'price',
        'description': 'Stock price chart over multiple years showing price trajectory.',
        'best_for': 'Long-term performance, price trends, market sentiment over time',
        'data_source': 'price_history'
    },
    'historical_financials': {
        'name': 'Historical Financials (Revenue, Operating Income, EPS)',
        'category': 'growth',
        'description': 'Bar chart of Revenue (blue) and Operating Income (green) with EPS line (orange) overlay.',
        'best_for': 'Growth narratives, profitability trends, business trajectory',
        'data_source': 'income_statement'
    },
    'performance_metrics': {
        'name': 'Historical Performance Metrics (Margins & ROIC)',
        'category': 'profitability',
        'description': 'Gross Margin, Pretax Margin, and Return on Invested Capital over time.',
        'best_for': 'Moat analysis, competitive advantage, margin expansion/contraction, capital efficiency',
        'data_source': 'ratios'
    },
    
    # Balance Sheet & Cash Flow Charts
    'shares_outstanding': {
        'name': 'Shares Outstanding (Diluted)',
        'category': 'capital_allocation',
        'description': 'Weighted average diluted shares over time. Declining = buybacks, rising = dilution.',
        'best_for': 'Buyback stories, dilution concerns, shareholder-friendly management, per-share growth',
        'data_source': 'income_statement'
    },
    'debt_vs_fcf': {
        'name': 'Long Term Debt vs Free Cash Flow',
        'category': 'financial_health',
        'description': 'Bar chart comparing debt levels (red) to cash generation (green).',
        'best_for': 'Debt serviceability, deleveraging stories, financial risk assessment',
        'data_source': 'balance_sheet,cash_flow'
    },
    'cash_vs_debt': {
        'name': 'Total Cash vs Long Term Debt',
        'category': 'financial_health',
        'description': 'Balance sheet strength - cash position (green) vs debt obligations (red).',
        'best_for': 'Fortress balance sheet, net cash position, financial flexibility',
        'data_source': 'balance_sheet'
    },
    'retained_earnings': {
        'name': 'Retained Earnings Trend',
        'category': 'capital_allocation',
        'description': 'Accumulated profits over time. Area chart showing long-term wealth creation.',
        'best_for': 'Compounding stories, long-term value creation, reinvestment capacity',
        'data_source': 'balance_sheet'
    },
    
    # Operational Efficiency Charts
    'receivables_vs_revenue': {
        'name': 'Accounts Receivable vs Revenue',
        'category': 'operational',
        'description': 'AR (orange bars) vs Revenue (blue line). Rising AR faster than revenue = collection issues.',
        'best_for': 'Quality of earnings, collection efficiency, red flag detection, working capital',
        'data_source': 'balance_sheet,income_statement'
    },
    'inventory_vs_revenue': {
        'name': 'Inventory vs Revenue',
        'category': 'operational',
        'description': 'Inventory levels (cyan bars) relative to sales (blue line). For product companies.',
        'best_for': 'Inventory management, demand signals, supply chain health, working capital efficiency',
        'data_source': 'balance_sheet,income_statement'
    },
    'goodwill_vs_assets': {
        'name': 'Goodwill vs Total Assets',
        'category': 'asset_quality',
        'description': 'Intangible assets from acquisitions (pink bars) relative to total assets (green line).',
        'best_for': 'M&A integration risk, write-off risk, asset quality, acquisition strategy',
        'data_source': 'balance_sheet'
    },
    
    # Dividend & Income Charts
    'dividend_sustainability': {
        'name': 'Dividend Sustainability Analysis',
        'category': 'dividends',
        'description': 'EPS (blue), FCF/Share (green dashed), Dividend/Share (purple bars), and Payout Ratio (red line).',
        'best_for': 'Income investing, dividend safety, payout growth potential, dividend coverage',
        'data_source': 'income_statement,cash_flow,ratios'
    },
}


# =============================================================================
# Financial Data Fetching (FMP API)
# =============================================================================

def fetch_financial_data_for_charts(ticker: str) -> dict:
    """
    Fetch comprehensive financial data from FMP for chart generation.
    
    This data powers all of Fortusight's financial visualizations including
    historical performance, balance sheet analysis, and profitability metrics.
    """
    # Check both possible env var names
    api_key = FMP_KEY or os.environ.get('FMP_API_KEY') or os.environ.get('FMP_KEY')
    
    if not api_key:
        print("  ⚠️  FMP_KEY/FMP_API_KEY not set, skipping financial chart data fetch")
        return {}
    
    # API key loaded from environment
    
    data = {}
    
    try:
        with httpx.Client(timeout=30) as client:
            # Use the new "stable" API endpoints (v3 legacy endpoints are deprecated)
            base_stable = "https://financialmodelingprep.com/stable"
            
            # Income statement (stable API)
            url = f"{base_stable}/income-statement"
            params = {"symbol": ticker, "period": "annual", "limit": 15, "apikey": api_key}
            response = client.get(url, params=params)
            if response.status_code == 200:
                result = response.json()
                if result and isinstance(result, list):
                    data['income_statement'] = result
                    print(f"  ✓ Fetched income statement ({len(result)} records)")
                else:
                    print(f"  ⚠️  Income statement returned empty or invalid: {str(result)[:100]}")
            else:
                print(f"  ⚠️  Income statement failed: {response.status_code} - {response.text[:100]}")
            
            # Balance sheet (stable API)
            url = f"{base_stable}/balance-sheet-statement"
            params = {"symbol": ticker, "period": "annual", "limit": 15, "apikey": api_key}
            response = client.get(url, params=params)
            if response.status_code == 200:
                result = response.json()
                if result and isinstance(result, list):
                    data['balance_sheet'] = result
                    print(f"  ✓ Fetched balance sheet ({len(result)} records)")
                else:
                    print(f"  ⚠️  Balance sheet returned empty")
            else:
                print(f"  ⚠️  Balance sheet failed: {response.status_code}")
            
            # Cash flow statement (stable API)
            url = f"{base_stable}/cash-flow-statement"
            params = {"symbol": ticker, "period": "annual", "limit": 15, "apikey": api_key}
            response = client.get(url, params=params)
            if response.status_code == 200:
                result = response.json()
                if result and isinstance(result, list):
                    data['cash_flow'] = result
                    print(f"  ✓ Fetched cash flow ({len(result)} records)")
                else:
                    print(f"  ⚠️  Cash flow returned empty")
            else:
                print(f"  ⚠️  Cash flow failed: {response.status_code}")
            
            # Financial ratios (stable API)
            url = f"{base_stable}/ratios"
            params = {"symbol": ticker, "period": "annual", "limit": 15, "apikey": api_key}
            response = client.get(url, params=params)
            if response.status_code == 200:
                result = response.json()
                if result and isinstance(result, list):
                    data['ratios'] = result
                    print(f"  ✓ Fetched ratios ({len(result)} records)")
                else:
                    print(f"  ⚠️  Ratios returned empty")
            else:
                print(f"  ⚠️  Ratios failed: {response.status_code}")
            
            # Key metrics (stable API)
            url = f"{base_stable}/key-metrics"
            params = {"symbol": ticker, "period": "annual", "limit": 15, "apikey": api_key}
            response = client.get(url, params=params)
            if response.status_code == 200:
                result = response.json()
                if result and isinstance(result, list):
                    data['key_metrics'] = result
                    print(f"  ✓ Fetched key metrics ({len(result)} records)")
                else:
                    print(f"  ⚠️  Key metrics returned empty")
            else:
                print(f"  ⚠️  Key metrics failed: {response.status_code}")
            
            # Historical price data (stable API)
            end_date = datetime.now()
            start_date = end_date - timedelta(days=5 * 365)
            url = f"{base_stable}/historical-price-eod/full"
            params = {
                "symbol": ticker,
                "from": start_date.strftime('%Y-%m-%d'),
                "to": end_date.strftime('%Y-%m-%d'),
                "apikey": api_key
            }
            response = client.get(url, params=params)
            if response.status_code == 200:
                result = response.json()
                if result:
                    # Stable API returns list directly or with 'historical' key
                    if isinstance(result, list):
                        data['price_history'] = {'historical': result}
                        print(f"  ✓ Fetched price history ({len(result)} days)")
                    elif isinstance(result, dict):
                        data['price_history'] = result
                        hist_count = len(result.get('historical', result.get('data', [])))
                        print(f"  ✓ Fetched price history ({hist_count} days)")
                else:
                    print(f"  ⚠️  Price history returned empty")
            else:
                print(f"  ⚠️  Price history failed: {response.status_code}")
                
    except Exception as e:
        print(f"  ⚠️  Error fetching financial data for charts: {e}")
    
    return data


# =============================================================================
# Chart Selection Intelligence (o3)
# =============================================================================

def analyze_financial_data_for_chart_selection(financial_data: dict, dcf_data: dict) -> dict:
    """
    Analyze financial data to extract key insights for o3 chart selection.
    Returns a summary of notable trends and data availability.
    
    This analysis helps Fortusight's AI select the most impactful charts
    for each investment narrative.
    """
    analysis = {
        'available_charts': [],
        'notable_trends': [],
        'data_highlights': {},
        'recommendations': []
    }
    
    # Check for price history data
    price_data = financial_data.get('price_history', {})
    if price_data and (price_data.get('historical') or price_data.get('data')):
        analysis['available_charts'].append('historical_price')
    
    # Check DCF/Scenario data (from Fortusight's valuation models)
    if dcf_data:
        analysis['available_charts'].extend(['scenario_comparison', 'eps_projections'])
        
        # Extract return expectations
        returns = {}
        for scenario in ['Bear', 'Base', 'Bull']:
            ret = dcf_data.get(scenario, {}).get('total_annualized_return')
            if ret:
                returns[scenario] = ret
        
        if returns:
            analysis['data_highlights']['expected_returns'] = returns
            base_return = returns.get('Base', 0)
            if base_return > 0.15:
                analysis['notable_trends'].append(f"High expected returns: Base case shows {base_return*100:.1f}% annual return")
            elif base_return < 0.05:
                analysis['notable_trends'].append(f"Modest expected returns: Base case shows only {base_return*100:.1f}% annual return")
    
    # Analyze income statement - ALWAYS add historical_financials if we have income data
    income_data = financial_data.get('income_statement', [])
    if income_data:
        # Always make these available when we have income statement data
        analysis['available_charts'].append('historical_financials')
        analysis['available_charts'].append('shares_outstanding')  # Shares data comes from income stmt
        
        try:
            df = pd.DataFrame(income_data).sort_values('date')
            
            # Use last 5 years for trend analysis (more relevant than 10+ year history)
            recent_df = df.tail(5) if len(df) >= 5 else df
            years_analyzed = len(recent_df)
            
            if len(recent_df) >= 2:
                # ============ REVENUE ANALYSIS ============
                first_rev = recent_df.iloc[0].get('revenue', 0)
                last_rev = recent_df.iloc[-1].get('revenue', 0)
                
                # Multi-year trend
                if first_rev and last_rev and first_rev > 0:
                    rev_cagr = (last_rev / first_rev) ** (1/years_analyzed) - 1
                    analysis['data_highlights']['revenue_cagr'] = rev_cagr
                    analysis['data_highlights']['revenue_cagr_years'] = years_analyzed
                    
                    # YoY (last year) change
                    if len(recent_df) >= 2:
                        prev_year_rev = recent_df.iloc[-2].get('revenue', 0)
                        if prev_year_rev and prev_year_rev > 0:
                            yoy_rev_change = (last_rev - prev_year_rev) / prev_year_rev
                            analysis['data_highlights']['revenue_yoy'] = yoy_rev_change
                            
                            # Flag trend divergence
                            if rev_cagr > 0.05 and yoy_rev_change < 0:
                                analysis['notable_trends'].append(f"⚠️ Revenue growth slowing: {yoy_rev_change*100:+.1f}% last year vs {rev_cagr*100:.1f}% CAGR over {years_analyzed} years")
                            elif rev_cagr < 0.05 and yoy_rev_change > 0.10:
                                analysis['notable_trends'].append(f"✓ Revenue accelerating: {yoy_rev_change*100:+.1f}% last year vs {rev_cagr*100:.1f}% CAGR over {years_analyzed} years")
                            elif rev_cagr > 0.15:
                                analysis['notable_trends'].append(f"Strong revenue growth: {rev_cagr*100:.1f}% CAGR (last {years_analyzed} years), {yoy_rev_change*100:+.1f}% YoY")
                            elif rev_cagr < 0:
                                analysis['notable_trends'].append(f"Declining revenue: {rev_cagr*100:.1f}% CAGR (last {years_analyzed} years), {yoy_rev_change*100:+.1f}% YoY")
                
                # ============ EPS ANALYSIS ============
                first_eps = recent_df.iloc[0].get('eps', 0)
                last_eps = recent_df.iloc[-1].get('eps', 0)
                if first_eps and last_eps and first_eps != 0:
                    eps_change = (last_eps - first_eps) / abs(first_eps)
                    analysis['data_highlights']['eps_growth'] = eps_change
                    
                    # YoY EPS
                    if len(recent_df) >= 2:
                        prev_eps = recent_df.iloc[-2].get('eps', 0)
                        if prev_eps and prev_eps != 0:
                            yoy_eps = (last_eps - prev_eps) / abs(prev_eps)
                            analysis['data_highlights']['eps_yoy'] = yoy_eps
                
                # ============ SHARES OUTSTANDING ANALYSIS ============
                first_shares = recent_df.iloc[0].get('weightedAverageShsOutDil', 0)
                last_shares = recent_df.iloc[-1].get('weightedAverageShsOutDil', 0)
                if first_shares and last_shares:
                    share_change = (last_shares - first_shares) / first_shares
                    analysis['data_highlights']['share_count_change'] = share_change
                    analysis['data_highlights']['share_count_years'] = years_analyzed
                    
                    # YoY share count change
                    yoy_share_change = None
                    if len(recent_df) >= 2:
                        prev_shares = recent_df.iloc[-2].get('weightedAverageShsOutDil', 0)
                        if prev_shares:
                            yoy_share_change = (last_shares - prev_shares) / prev_shares
                            analysis['data_highlights']['share_count_yoy'] = yoy_share_change
                    
                    # Build trend description with YoY context
                    trend_desc = ""
                    if share_change < -0.05:
                        trend_desc = f"Active buybacks: Share count down {abs(share_change)*100:.1f}% over {years_analyzed} years"
                    elif share_change > 0.10:
                        trend_desc = f"Dilution: Share count up {share_change*100:.1f}% over {years_analyzed} years"
                    elif share_change > 0.02:
                        trend_desc = f"Modest dilution: Share count up {share_change*100:.1f}% over {years_analyzed} years"
                    else:
                        trend_desc = f"Stable share count: ~{share_change*100:+.1f}% over {years_analyzed} years"
                    
                    # Add YoY context and flag divergence
                    if yoy_share_change is not None:
                        # Check for trend reversal
                        if share_change < -0.02 and yoy_share_change > 0.01:
                            analysis['notable_trends'].append(f"⚠️ Buybacks slowing/paused: Shares UP {yoy_share_change*100:+.1f}% last year despite {abs(share_change)*100:.1f}% reduction over {years_analyzed} years")
                        elif share_change > 0.02 and yoy_share_change < -0.02:
                            analysis['notable_trends'].append(f"✓ Buybacks resuming: Shares DOWN {abs(yoy_share_change)*100:.1f}% last year (reversing prior dilution)")
                        else:
                            analysis['notable_trends'].append(f"{trend_desc} ({yoy_share_change*100:+.1f}% YoY)")
                    else:
                        analysis['notable_trends'].append(trend_desc)
        except Exception as e:
            print(f"  ⚠️  Error in income statement analysis: {e}")
            pass
    
    # Analyze balance sheet - ALWAYS add balance sheet charts when we have the data
    balance_data = financial_data.get('balance_sheet', [])
    cashflow_data = financial_data.get('cash_flow', [])
    
    if balance_data:
        # Always add balance sheet charts when data exists
        analysis['available_charts'].extend(['cash_vs_debt', 'retained_earnings'])
        if cashflow_data:
            analysis['available_charts'].append('debt_vs_fcf')
        
        try:
            df = pd.DataFrame(balance_data).sort_values('date')
            latest = df.iloc[-1] if len(df) > 0 else {}
            
            # Debt analysis
            long_term_debt = latest.get('longTermDebt', 0) or 0
            total_cash = latest.get('cashAndShortTermInvestments', 0) or latest.get('cashAndCashEquivalents', 0) or 0
            total_assets = latest.get('totalAssets', 0) or 0
            
            if long_term_debt > 0 or total_cash > 0:
                net_debt = long_term_debt - total_cash
                analysis['data_highlights']['net_debt'] = net_debt
                
                if net_debt < 0:
                    analysis['notable_trends'].append(f"Net cash position: ${abs(net_debt)/1e9:.1f}B more cash than debt")
                elif total_assets and long_term_debt / total_assets > 0.3:
                    analysis['notable_trends'].append(f"High debt: Long-term debt is {long_term_debt/total_assets*100:.1f}% of assets")
            
            # Goodwill analysis
            goodwill = latest.get('goodwill', 0) or 0
            if goodwill and total_assets:
                goodwill_pct = goodwill / total_assets
                analysis['data_highlights']['goodwill_pct'] = goodwill_pct
                if goodwill_pct > 0.2:
                    analysis['notable_trends'].append(f"High goodwill: {goodwill_pct*100:.1f}% of total assets (M&A integration risk)")
                    analysis['available_charts'].append('goodwill_vs_assets')
            
            # Inventory (for product companies)
            inventory = latest.get('inventory', 0) or 0
            if inventory > 0:
                analysis['available_charts'].append('inventory_vs_revenue')
            
            # Retained earnings
            retained = latest.get('retainedEarnings', 0) or 0
            if retained:
                analysis['data_highlights']['retained_earnings'] = retained
                analysis['available_charts'].append('retained_earnings')
                
            # Receivables
            receivables = latest.get('netReceivables', 0) or 0
            if receivables > 0:
                analysis['available_charts'].append('receivables_vs_revenue')
                
        except Exception:
            pass
    
    # Analyze ratios for profitability - ALWAYS add performance_metrics if we have ratios
    ratios_data = financial_data.get('ratios', [])
    if ratios_data or income_data:  # Can calculate margins from income statement too
        analysis['available_charts'].append('performance_metrics')
        
        try:
            df = pd.DataFrame(ratios_data).sort_values('date')
            latest = df.iloc[-1] if len(df) > 0 else {}
            
            gross_margin = latest.get('grossProfitMargin', 0)
            if gross_margin:
                analysis['data_highlights']['gross_margin'] = gross_margin
                if gross_margin > 0.5:
                    analysis['notable_trends'].append(f"High gross margin: {gross_margin*100:.1f}% indicates pricing power")
                elif gross_margin < 0.2:
                    analysis['notable_trends'].append(f"Low gross margin: {gross_margin*100:.1f}% (commodity-like business)")
        except Exception:
            pass
    
    # Check for dividend data
    key_metrics = financial_data.get('key_metrics', [])
    if key_metrics:
        try:
            df = pd.DataFrame(key_metrics)
            latest = df.iloc[-1] if len(df) > 0 else {}
            
            div_yield = latest.get('dividendYield', 0)
            if div_yield and div_yield > 0.01:
                analysis['available_charts'].append('dividend_sustainability')
                analysis['data_highlights']['dividend_yield'] = div_yield
                if div_yield > 0.03:
                    analysis['notable_trends'].append(f"Meaningful dividend: {div_yield*100:.1f}% yield")
        except Exception:
            pass
    
    # Deduplicate available charts
    analysis['available_charts'] = list(set(analysis['available_charts']))
    
    return analysis


def generate_chart_selection_prompt(analysis: dict, story_strategy: str = "") -> str:
    """
    Generate a prompt for o3 to select the most relevant charts and specify exact placement.
    
    This is where Fortusight's AI intelligence comes in - matching the right visualizations
    to the investment narrative.
    """
    available = analysis.get('available_charts', [])
    trends = analysis.get('notable_trends', [])
    highlights = analysis.get('data_highlights', {})
    
    # Build chart catalog for the prompt
    chart_descriptions = []
    for chart_id in available:
        if chart_id in AVAILABLE_CHARTS:
            chart = AVAILABLE_CHARTS[chart_id]
            chart_descriptions.append(f"- **{chart_id}**: {chart['name']}\n  {chart['description']}\n  Best for: {chart['best_for']}")
    
    prompt = f"""You are selecting visual charts to include in a Substack investment article and determining EXACTLY where each chart should be placed.

AVAILABLE CHARTS:
{chr(10).join(chart_descriptions)}

DATA INSIGHTS DISCOVERED:
{chr(10).join(f'- {t}' for t in trends) if trends else '- No notable trends identified'}

KEY DATA POINTS:
{json.dumps(highlights, indent=2, default=str) if highlights else 'None available'}

===== STORY STRATEGY (from Step 1) =====
{story_strategy if story_strategy else 'No strategy provided'}
===== END STRATEGY =====

YOUR TASK:
1. Read the story strategy carefully - understand the ARTICLE TYPE, HOOK, NARRATIVE, and STRUCTURE
2. Select 2-4 charts that BEST SUPPORT the specific narrative angle
3. For each chart, specify EXACTLY where it should appear in the article

SELECTION GUIDELINES:
1. Select 2-4 charts total
2. Choose charts that best support the narrative - whether historical, financial, or projection charts
3. Historical charts (e.g., historical_financials, performance_metrics) show proven track record
4. Projection charts (scenario_comparison, eps_projections) visualize expected returns

SELECTION CRITERIA:
1. Charts should DIRECTLY SUPPORT points made in the strategy
2. Match charts to specific sections mentioned in the strategy
3. Consider the timing context (earnings preview/reaction, thesis update, etc.)
4. Prioritize charts that show something the strategy wants to highlight
5. Balance between "where we've been" (historical) and "where we're going" (projections)

PLACEMENT GUIDELINES:
- Read the strategy's structure and identify specific sections
- Place charts where they provide VISUAL PROOF of claims
- Example placements:
  - "After the hook, when introducing the company's track record"
  - "In the valuation section, right after discussing expected returns"  
  - "When addressing the bear case about debt levels"
  - "At the bottom line section to reinforce the investment thesis"

**CRITICAL - PLACEMENT MUST DIRECTLY MATCH CHART CONTENT:**
- A "Shares Outstanding" chart should ONLY go in a section about buybacks, dilution, or capital allocation
- A "Debt vs FCF" chart should ONLY go in a section about leverage, debt, or financial health
- A "Scenario Comparison" chart should ONLY go in valuation or price target sections
- DO NOT force-fit charts into unrelated sections (e.g., don't put shares chart in a regulatory risk section)
- If a chart doesn't have a natural home in the article structure, DON'T SELECT IT
- Better to have 2 well-placed charts than 4 awkwardly placed ones

BAD PLACEMENT EXAMPLES (DO NOT DO):
- Shares Outstanding chart in "Regulatory Risks" section (unrelated)
- Historical Financials chart in "Management Team" section (unless discussing execution track record)
- Debt chart in "Growth Opportunities" section (wrong topic)

GOOD PLACEMENT EXAMPLES:
- Shares Outstanding chart in "Capital Allocation" or "Buyback Program" section
- Scenario Comparison chart in "Valuation" or "What's Priced In" section
- Historical Financials chart in "Business Performance" or "Track Record" section

OUTPUT FORMAT (JSON):
{{
  "selected_charts": [
    {{
      "chart_id": "chart_name",
      "reason": "Specific reason this chart supports the narrative from the strategy",
      "placement_section": "Which section of the article (from the strategy)",
      "placement_instruction": "Exact instruction for the writer - e.g., 'Place this immediately after discussing the company's capital allocation track record. Introduce with something like: Here is what that looks like visually...'"
    }}
  ],
  "omitted_charts_reason": "Brief explanation of why other charts were not selected given this specific story angle"
}}"""
    
    return prompt


def select_charts_with_o3(analysis: dict, story_strategy: str = "") -> list:
    """
    Use o3 to intelligently select which charts to include based on the story.
    Returns list of chart selections with placement instructions.
    
    This is the core of Fortusight's intelligent chart selection - matching
    visualizations to the investment narrative.
    """
    client = OpenAI()
    
    prompt = generate_chart_selection_prompt(analysis, story_strategy)
    
    print("\n🎯 o3 analyzing which charts best support the narrative...")
    
    try:
        response = client.chat.completions.create(
            model="o3-mini",
            messages=[
                {"role": "system", "content": "You are an expert at selecting data visualizations that support investment narratives. You understand what charts resonate with sophisticated retail investors. You carefully read story strategies and match charts to specific sections."},
                {"role": "user", "content": prompt}
            ],
        )
        
        response_text = response.choices[0].message.content
        
        # Parse the JSON response
        import re
        json_match = re.search(r'\{[\s\S]*\}', response_text)
        if json_match:
            result = json.loads(json_match.group())
            selected = result.get('selected_charts', [])
            
            # Define chart categories for logging
            historical_charts = {
                'historical_financials', 'performance_metrics', 'shares_outstanding',
                'debt_vs_fcf', 'cash_vs_debt', 'retained_earnings', 'receivables_vs_revenue',
                'inventory_vs_revenue', 'goodwill_vs_assets', 'dividend_sustainability'
            }
            
            print(f"  ✓ o3 selected: {len(selected)} charts")
            for chart in selected:
                chart_id = chart.get('chart_id')
                section = chart.get('placement_section', '')
                instruction = chart.get('placement_instruction', chart.get('placement_hint', ''))
                
                # Normalize field names for backwards compatibility
                if 'placement_instruction' in chart and 'placement_hint' not in chart:
                    chart['placement_hint'] = chart['placement_instruction']
                
                chart_type = "📈 HISTORICAL" if chart_id in historical_charts else "🔮 PROJECTION"
                print(f"    {chart_type} {chart_id}")
                print(f"       Section: {section[:50]}..." if section else "       Section: (not specified)")
                print(f"       Placement: {instruction[:60]}..." if instruction else "")
            
            if result.get('omitted_charts_reason'):
                print(f"\n  ℹ️  Why others omitted: {result.get('omitted_charts_reason')[:100]}...")
            
            return selected
        else:
            print("  ⚠️  Could not parse chart selection, using balanced defaults")
            return [
                {'chart_id': 'historical_financials', 'placement_hint': 'Early in the article when discussing business trajectory', 'reason': 'Shows proven track record'},
                {'chart_id': 'performance_metrics', 'placement_hint': 'When discussing competitive advantages and moat', 'reason': 'Margins reveal pricing power'},
                {'chart_id': 'scenario_comparison', 'placement_hint': 'In the valuation section', 'reason': 'Visualizes expected returns'}
            ]
            
    except Exception as e:
        print(f"  ⚠️  Error in chart selection: {e}")
        return [
            {'chart_id': 'historical_financials', 'placement_hint': 'Early in the article when discussing business trajectory', 'reason': 'Shows proven track record'},
            {'chart_id': 'scenario_comparison', 'placement_hint': 'In the valuation section', 'reason': 'Visualizes expected returns'}
        ]


# =============================================================================
# Chart Creation Functions
# =============================================================================
# Each function creates a specific type of chart using Plotly.
# Charts are styled consistently with Fortusight's visual identity.
# =============================================================================

def create_historical_price_chart(price_data: dict, company_name: str = "") -> Optional[go.Figure]:
    """Create a historical stock price chart."""
    if not price_data:
        return None
    
    try:
        # Handle different response formats
        historical = price_data.get('historical', price_data.get('data', []))
        if not historical:
            return None
        
        df = pd.DataFrame(historical)
        df['date'] = pd.to_datetime(df['date'])
        df = df.sort_values('date')
        
        # Use adjClose if available, otherwise close
        price_col = 'adjClose' if 'adjClose' in df.columns else 'close'
        
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=df['date'], y=df[price_col],
            mode='lines', name='Stock Price',
            line=dict(color='#636EFA', width=2),
            fill='tozeroy', fillcolor='rgba(99,110,250,0.1)'
        ))
        
        title = "Historical Stock Price"
        if company_name:
            title = f"{company_name}: {title}"
        
        fig.update_layout(
            title=dict(text=title, font=dict(size=18)),
            xaxis_title="Date",
            yaxis_title="Price ($)",
            yaxis_tickprefix="$",
            height=450,
            width=900,
            template='plotly_white',
            margin=dict(l=60, r=40, t=60, b=60)
        )
        
        return fig
    except Exception as e:
        print(f"  ⚠️  Error creating historical price chart: {e}")
        return None


def create_scenario_comparison_chart(dcf_data: dict, company_name: str = "") -> Optional[go.Figure]:
    """
    Create a 10-year outlook line chart showing the growth of a $10,000 investment.
    Based on Fortusight's DCF valuation scenarios.
    """
    if not dcf_data:
        return None
    
    scenarios = ['Bear', 'Base', 'Bull']
    colors = {'Bear': '#EF553B', 'Base': '#636EFA', 'Bull': '#00CC96'}
    years = list(range(0, 11))  # Start at 0 for initial investment
    initial_investment = 10000

    fig = go.Figure()
    returns = {}

    for scenario in scenarios:
        annual_return = dcf_data.get(scenario, {}).get('total_annualized_return')
        if annual_return is not None:
            returns[scenario] = annual_return
            investment_growth = [initial_investment * ((1 + annual_return) ** year) for year in years]
            fig.add_trace(go.Scatter(
                x=years,
                y=investment_growth,
                mode='lines+markers',
                name=f'{scenario} ({annual_return*100:.1f}%/yr)',
                line=dict(color=colors[scenario], width=3),
                marker=dict(size=6),
                hovertemplate='Year %{x}: $%{y:,.0f}<extra></extra>'
            ))

    # Calculate and plot probability-weighted expected return
    if all(r in returns for r in scenarios):
        expected_return = (returns['Bear'] * 0.25) + (returns['Base'] * 0.50) + (returns['Bull'] * 0.25)
        expected_growth = [initial_investment * ((1 + expected_return) ** year) for year in years]
        fig.add_trace(go.Scatter(
            x=years,
            y=expected_growth,
            mode='lines',
            name=f'Expected ({expected_return*100:.1f}%/yr)',
            line=dict(color='#AB63FA', dash='dot', width=2),
            hovertemplate='Year %{x}: $%{y:,.0f}<extra></extra>'
        ))

    # Treasury benchmark
    risk_free_rate = 0.043
    treasury_growth = [initial_investment * ((1 + risk_free_rate) ** year) for year in years]
    fig.add_trace(go.Scatter(
        x=years,
        y=treasury_growth,
        mode='lines',
        name='10Y Treasury (4.3%)',
        line=dict(color='#FFA15A', dash='dash', width=2),
        hovertemplate='Year %{x}: $%{y:,.0f}<extra></extra>'
    ))
    
    title = f"Growth of $10,000 Investment Over 10 Years"
    if company_name:
        title = f"{company_name}: {title}"
    
    fig.update_layout(
        title=dict(text=title, font=dict(size=18)),
        xaxis_title="Years",
        yaxis_title="Investment Value ($)",
        height=500,
        width=900,
        showlegend=True,
        legend=dict(
            yanchor="top",
            y=0.99,
            xanchor="left",
            x=0.01,
            bgcolor="rgba(255,255,255,0.8)"
        ),
        xaxis=dict(tickmode='linear', tick0=0, dtick=1),
        yaxis=dict(tickprefix='$', tickformat=',.0f'),
        template='plotly_white',
        margin=dict(l=60, r=40, t=60, b=60)
    )
    
    return fig


def create_historical_financials_chart(income_data: list, company_name: str = "") -> Optional[go.Figure]:
    """
    Create a historical financials chart showing Revenue, Operating Income, and EPS.
    A core visualization in Fortusight's financial analysis.
    """
    if not income_data:
        return None
    
    try:
        df = pd.DataFrame(income_data)
        if df.empty:
            return None
        
        df['date'] = pd.to_datetime(df['date'])
        df = df.sort_values('date')
        
        # Take last 10 years
        df = df.tail(10)
        
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        
        # Revenue bars
        fig.add_trace(
            go.Bar(
                x=df['date'],
                y=df['revenue'],
                name='Revenue',
                marker_color='#636EFA',
                opacity=0.7
            ),
            secondary_y=False
        )
        
        # Operating Income bars
        fig.add_trace(
            go.Bar(
                x=df['date'],
                y=df['operatingIncome'],
                name='Operating Income',
                marker_color='#00CC96',
                opacity=0.7
            ),
            secondary_y=False
        )
        
        # EPS line on secondary axis
        fig.add_trace(
            go.Scatter(
                x=df['date'],
                y=df['eps'],
                name='EPS',
                mode='lines+markers',
                line=dict(color='#EF553B', width=3),
                marker=dict(size=8)
            ),
            secondary_y=True
        )
        
        title = "Historical Financial Performance"
        if company_name:
            title = f"{company_name}: {title}"
        
        fig.update_layout(
            title=dict(text=title, font=dict(size=18)),
            height=500,
            width=900,
            barmode='group',
            template='plotly_white',
            legend=dict(
                yanchor="top",
                y=0.99,
                xanchor="left",
                x=0.01,
                bgcolor="rgba(255,255,255,0.8)"
            ),
            margin=dict(l=60, r=60, t=60, b=60)
        )
        
        fig.update_yaxes(title_text="Revenue / Operating Income ($)", secondary_y=False, tickprefix='$', tickformat='.2s')
        fig.update_yaxes(title_text="Earnings Per Share ($)", secondary_y=True, tickprefix='$')
        fig.update_xaxes(title_text="Fiscal Year")
        
        return fig
        
    except Exception as e:
        print(f"  ⚠️  Error creating historical financials chart: {e}")
        return None


def create_eps_growth_chart(dcf_data: dict, company_name: str = "") -> Optional[go.Figure]:
    """
    Create a chart showing projected EPS growth across Fortusight's scenarios.
    """
    if not dcf_data:
        return None
    
    try:
        years = list(range(1, 11))
        scenarios = ['Bear', 'Base', 'Bull']
        colors = {'Bear': '#EF553B', 'Base': '#636EFA', 'Bull': '#00CC96'}
        
        fig = go.Figure()
        
        for scenario in scenarios:
            if scenario in dcf_data and dcf_data[scenario]:
                dcf_results = dcf_data[scenario].get('dcf_run_results', {})
                if dcf_results:
                    projected_ni = dcf_results.get('projected_net_incomes_list', [])
                    projected_shares = dcf_results.get('projected_shares_list', [])
                    
                    if projected_ni and projected_shares and len(projected_ni) == len(projected_shares):
                        eps_list = [ni/shares for ni, shares in zip(projected_ni, projected_shares)]
                        
                        fig.add_trace(go.Scatter(
                            x=years[:len(eps_list)],
                            y=eps_list,
                            mode='lines+markers',
                            name=f'{scenario} Case',
                            line=dict(color=colors[scenario], width=3),
                            marker=dict(size=6),
                            hovertemplate='Year %{x}: $%{y:.2f}<extra></extra>'
                        ))
        
        if len(fig.data) == 0:
            return None
        
        title = "Projected EPS by Scenario (10-Year)"
        if company_name:
            title = f"{company_name}: {title}"
        
        fig.update_layout(
            title=dict(text=title, font=dict(size=18)),
            xaxis_title="Projection Year",
            yaxis_title="Earnings Per Share ($)",
            height=450,
            width=900,
            showlegend=True,
            legend=dict(
                yanchor="top",
                y=0.99,
                xanchor="left",
                x=0.01,
                bgcolor="rgba(255,255,255,0.8)"
            ),
            xaxis=dict(tickmode='linear', tick0=1, dtick=1),
            yaxis=dict(tickprefix='$'),
            template='plotly_white',
            margin=dict(l=60, r=40, t=60, b=60)
        )
        
        return fig
        
    except Exception as e:
        print(f"  ⚠️  Error creating EPS growth chart: {e}")
        return None


def create_performance_metrics_chart(ratios_data: list, income_data: list, company_name: str = "") -> Optional[go.Figure]:
    """Create a chart showing Gross Margin, Pretax Margin, and ROIC over time."""
    if not ratios_data and not income_data:
        return None
    
    try:
        fig = go.Figure()
        
        # Calculate margins from income statement if available
        if income_data:
            income_df = pd.DataFrame(income_data)
            income_df['date'] = pd.to_datetime(income_df['date'])
            income_df = income_df.sort_values('date').tail(10)
            
            if 'grossProfit' in income_df.columns and 'revenue' in income_df.columns:
                income_df['grossMargin'] = income_df.apply(
                    lambda x: x['grossProfit'] / x['revenue'] if x['revenue'] else 0, axis=1
                )
                fig.add_trace(go.Scatter(
                    x=income_df['date'], y=income_df['grossMargin'],
                    mode='lines+markers', name='Gross Margin',
                    line=dict(color='#636EFA', width=3)
                ))
            
            if 'operatingIncome' in income_df.columns and 'revenue' in income_df.columns:
                income_df['opMargin'] = income_df.apply(
                    lambda x: x['operatingIncome'] / x['revenue'] if x['revenue'] else 0, axis=1
                )
                fig.add_trace(go.Scatter(
                    x=income_df['date'], y=income_df['opMargin'],
                    mode='lines+markers', name='Operating Margin',
                    line=dict(color='#00CC96', width=3)
                ))
        
        # Add ROIC from ratios if available
        if ratios_data:
            ratios_df = pd.DataFrame(ratios_data)
            ratios_df['date'] = pd.to_datetime(ratios_df['date'])
            ratios_df = ratios_df.sort_values('date').tail(10)
            
            roic_col = None
            for col in ['returnOnCapitalEmployed', 'roic', 'returnOnInvestedCapital']:
                if col in ratios_df.columns:
                    roic_col = col
                    break
            
            if roic_col:
                fig.add_trace(go.Scatter(
                    x=ratios_df['date'], y=ratios_df[roic_col],
                    mode='lines+markers', name='ROIC',
                    line=dict(color='#AB63FA', width=3)
                ))
        
        if len(fig.data) == 0:
            return None
        
        title = "Profitability Metrics"
        if company_name:
            title = f"{company_name}: {title}"
        
        fig.update_layout(
            title=dict(text=title, font=dict(size=18)),
            xaxis_title="Year",
            yaxis_title="Margin / Return",
            yaxis_tickformat=".1%",
            height=450,
            width=900,
            template='plotly_white',
            legend=dict(yanchor="top", y=0.99, xanchor="left", x=0.01),
            margin=dict(l=60, r=40, t=60, b=60)
        )
        
        return fig
    except Exception as e:
        print(f"  ⚠️  Error creating performance metrics chart: {e}")
        return None


def create_shares_outstanding_chart(income_data: list, company_name: str = "") -> Optional[go.Figure]:
    """Create a chart showing shares outstanding trend (buyback indicator)."""
    if not income_data:
        return None
    
    try:
        df = pd.DataFrame(income_data)
        df['date'] = pd.to_datetime(df['date'])
        df = df.sort_values('date').tail(10)
        
        if 'weightedAverageShsOutDil' not in df.columns:
            return None
        
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=df['date'], y=df['weightedAverageShsOutDil'] / 1e9,
            mode='lines+markers', name='Shares Outstanding',
            line=dict(color='#636EFA', width=3),
            fill='tozeroy', fillcolor='rgba(99,110,250,0.2)'
        ))
        
        title = "Shares Outstanding (Billions)"
        if company_name:
            title = f"{company_name}: {title}"
        
        fig.update_layout(
            title=dict(text=title, font=dict(size=18)),
            xaxis_title="Year",
            yaxis_title="Shares (B)",
            height=450,
            width=900,
            template='plotly_white',
            margin=dict(l=60, r=40, t=60, b=60)
        )
        
        return fig
    except Exception as e:
        print(f"  ⚠️  Error creating shares outstanding chart: {e}")
        return None


def create_debt_vs_fcf_chart(balance_data: list, cashflow_data: list, company_name: str = "") -> Optional[go.Figure]:
    """Create a chart comparing long-term debt to free cash flow."""
    if not balance_data or not cashflow_data:
        return None
    
    try:
        balance_df = pd.DataFrame(balance_data)
        balance_df['date'] = pd.to_datetime(balance_df['date'])
        
        cashflow_df = pd.DataFrame(cashflow_data)
        cashflow_df['date'] = pd.to_datetime(cashflow_df['date'])
        
        merged = pd.merge(balance_df[['date', 'longTermDebt']], 
                         cashflow_df[['date', 'freeCashFlow']], 
                         on='date', how='inner').sort_values('date').tail(10)
        
        if merged.empty:
            return None
        
        fig = go.Figure()
        fig.add_trace(go.Bar(
            x=merged['date'], y=merged['longTermDebt'] / 1e9,
            name='Long-Term Debt', marker_color='#EF553B', opacity=0.7
        ))
        fig.add_trace(go.Bar(
            x=merged['date'], y=merged['freeCashFlow'] / 1e9,
            name='Free Cash Flow', marker_color='#00CC96', opacity=0.7
        ))
        
        title = "Debt vs Free Cash Flow (Billions)"
        if company_name:
            title = f"{company_name}: {title}"
        
        fig.update_layout(
            title=dict(text=title, font=dict(size=18)),
            xaxis_title="Year",
            yaxis_title="$ Billions",
            barmode='group',
            height=450,
            width=900,
            template='plotly_white',
            legend=dict(yanchor="top", y=0.99, xanchor="left", x=0.01),
            margin=dict(l=60, r=40, t=60, b=60)
        )
        
        return fig
    except Exception as e:
        print(f"  ⚠️  Error creating debt vs FCF chart: {e}")
        return None


def create_cash_vs_debt_chart(balance_data: list, company_name: str = "") -> Optional[go.Figure]:
    """Create a chart comparing cash position to debt."""
    if not balance_data:
        return None
    
    try:
        df = pd.DataFrame(balance_data)
        df['date'] = pd.to_datetime(df['date'])
        df = df.sort_values('date').tail(10)
        
        cash_col = 'cashAndShortTermInvestments' if 'cashAndShortTermInvestments' in df.columns else 'cashAndCashEquivalents'
        
        if cash_col not in df.columns and 'longTermDebt' not in df.columns:
            return None
        
        fig = go.Figure()
        if cash_col in df.columns:
            fig.add_trace(go.Bar(
                x=df['date'], y=df[cash_col] / 1e9,
                name='Cash & Investments', marker_color='#00CC96', opacity=0.7
            ))
        if 'longTermDebt' in df.columns:
            fig.add_trace(go.Bar(
                x=df['date'], y=df['longTermDebt'] / 1e9,
                name='Long-Term Debt', marker_color='#EF553B', opacity=0.7
            ))
        
        title = "Cash vs Debt (Billions)"
        if company_name:
            title = f"{company_name}: {title}"
        
        fig.update_layout(
            title=dict(text=title, font=dict(size=18)),
            xaxis_title="Year",
            yaxis_title="$ Billions",
            barmode='group',
            height=450,
            width=900,
            template='plotly_white',
            legend=dict(yanchor="top", y=0.99, xanchor="left", x=0.01),
            margin=dict(l=60, r=40, t=60, b=60)
        )
        
        return fig
    except Exception as e:
        print(f"  ⚠️  Error creating cash vs debt chart: {e}")
        return None


def create_retained_earnings_chart(balance_data: list, company_name: str = "") -> Optional[go.Figure]:
    """Create a retained earnings area chart."""
    if not balance_data:
        return None
    
    try:
        df = pd.DataFrame(balance_data)
        df['date'] = pd.to_datetime(df['date'])
        df = df.sort_values('date').tail(15)
        
        if 'retainedEarnings' not in df.columns:
            return None
        
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=df['date'], y=df['retainedEarnings'] / 1e9,
            mode='lines+markers', name='Retained Earnings',
            line=dict(color='#AB63FA', width=2),
            fill='tozeroy', fillcolor='rgba(171,99,250,0.2)'
        ))
        
        title = "Retained Earnings (Billions)"
        if company_name:
            title = f"{company_name}: {title}"
        
        fig.update_layout(
            title=dict(text=title, font=dict(size=18)),
            xaxis_title="Year",
            yaxis_title="$ Billions",
            height=450,
            width=900,
            template='plotly_white',
            margin=dict(l=60, r=40, t=60, b=60)
        )
        
        return fig
    except Exception as e:
        print(f"  ⚠️  Error creating retained earnings chart: {e}")
        return None


def create_receivables_vs_revenue_chart(balance_data: list, income_data: list, company_name: str = "") -> Optional[go.Figure]:
    """Create accounts receivable vs revenue chart."""
    if not balance_data or not income_data:
        return None
    
    try:
        balance_df = pd.DataFrame(balance_data)
        balance_df['date'] = pd.to_datetime(balance_df['date'])
        
        income_df = pd.DataFrame(income_data)
        income_df['date'] = pd.to_datetime(income_df['date'])
        
        merged = pd.merge(
            balance_df[['date', 'netReceivables']],
            income_df[['date', 'revenue']],
            on='date', how='inner'
        ).sort_values('date').tail(15)
        
        if merged.empty:
            return None
        
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        
        fig.add_trace(go.Bar(
            x=merged['date'], y=merged['netReceivables'] / 1e6,
            name='A/R', marker_color='#FFA15A', opacity=0.7
        ), secondary_y=False)
        
        fig.add_trace(go.Scatter(
            x=merged['date'], y=merged['revenue'] / 1e9,
            mode='lines+markers', name='Revenue',
            line=dict(color='#636EFA', width=2)
        ), secondary_y=True)
        
        title = "Accounts Receivable vs Revenue"
        if company_name:
            title = f"{company_name}: {title}"
        
        fig.update_layout(
            title=dict(text=title, font=dict(size=18)),
            height=450,
            width=900,
            template='plotly_white',
            legend=dict(yanchor="top", y=0.99, xanchor="left", x=0.01),
            margin=dict(l=60, r=60, t=60, b=60)
        )
        fig.update_yaxes(title_text="A/R ($ Millions)", secondary_y=False)
        fig.update_yaxes(title_text="Revenue ($ Billions)", secondary_y=True)
        
        return fig
    except Exception as e:
        print(f"  ⚠️  Error creating receivables vs revenue chart: {e}")
        return None


def create_inventory_vs_revenue_chart(balance_data: list, income_data: list, company_name: str = "") -> Optional[go.Figure]:
    """Create inventory vs revenue chart."""
    if not balance_data or not income_data:
        return None
    
    try:
        balance_df = pd.DataFrame(balance_data)
        balance_df['date'] = pd.to_datetime(balance_df['date'])
        
        income_df = pd.DataFrame(income_data)
        income_df['date'] = pd.to_datetime(income_df['date'])
        
        # Find inventory column
        inv_col = None
        for col in ['inventory', 'Inventory', 'netInventory']:
            if col in balance_df.columns:
                inv_col = col
                break
        
        if not inv_col:
            return None
        
        merged = pd.merge(
            balance_df[['date', inv_col]],
            income_df[['date', 'revenue']],
            on='date', how='inner'
        ).sort_values('date').tail(15)
        
        if merged.empty:
            return None
        
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        
        fig.add_trace(go.Bar(
            x=merged['date'], y=merged[inv_col] / 1e6,
            name='Inventory', marker_color='#19D3F3', opacity=0.7
        ), secondary_y=False)
        
        fig.add_trace(go.Scatter(
            x=merged['date'], y=merged['revenue'] / 1e9,
            mode='lines+markers', name='Revenue',
            line=dict(color='#636EFA', width=2)
        ), secondary_y=True)
        
        title = "Inventory vs Revenue"
        if company_name:
            title = f"{company_name}: {title}"
        
        fig.update_layout(
            title=dict(text=title, font=dict(size=18)),
            height=450,
            width=900,
            template='plotly_white',
            legend=dict(yanchor="top", y=0.99, xanchor="left", x=0.01),
            margin=dict(l=60, r=60, t=60, b=60)
        )
        fig.update_yaxes(title_text="Inventory ($ Millions)", secondary_y=False)
        fig.update_yaxes(title_text="Revenue ($ Billions)", secondary_y=True)
        
        return fig
    except Exception as e:
        print(f"  ⚠️  Error creating inventory vs revenue chart: {e}")
        return None


def create_goodwill_vs_assets_chart(balance_data: list, company_name: str = "") -> Optional[go.Figure]:
    """Create goodwill vs total assets chart."""
    if not balance_data:
        return None
    
    try:
        df = pd.DataFrame(balance_data)
        df['date'] = pd.to_datetime(df['date'])
        df = df.sort_values('date').tail(15)
        
        if 'goodwill' not in df.columns or 'totalAssets' not in df.columns:
            return None
        
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        
        fig.add_trace(go.Bar(
            x=df['date'], y=df['goodwill'] / 1e9,
            name='Goodwill', marker_color='#FF6692', opacity=0.7
        ), secondary_y=False)
        
        fig.add_trace(go.Scatter(
            x=df['date'], y=df['totalAssets'] / 1e9,
            mode='lines+markers', name='Total Assets',
            line=dict(color='#B6E880', width=2)
        ), secondary_y=True)
        
        title = "Goodwill vs Total Assets"
        if company_name:
            title = f"{company_name}: {title}"
        
        fig.update_layout(
            title=dict(text=title, font=dict(size=18)),
            height=450,
            width=900,
            template='plotly_white',
            legend=dict(yanchor="top", y=0.99, xanchor="left", x=0.01),
            margin=dict(l=60, r=60, t=60, b=60)
        )
        fig.update_yaxes(title_text="Goodwill ($ Billions)", secondary_y=False)
        fig.update_yaxes(title_text="Total Assets ($ Billions)", secondary_y=True)
        
        return fig
    except Exception as e:
        print(f"  ⚠️  Error creating goodwill vs assets chart: {e}")
        return None


def create_dividend_sustainability_chart(income_data: list, cashflow_data: list, company_name: str = "") -> Optional[go.Figure]:
    """Create dividend sustainability chart with EPS, FCF/Share, Div/Share, and Payout Ratio."""
    if not income_data or not cashflow_data:
        return None
    
    try:
        income_df = pd.DataFrame(income_data)
        income_df['date'] = pd.to_datetime(income_df['date'])
        
        cashflow_df = pd.DataFrame(cashflow_data)
        cashflow_df['date'] = pd.to_datetime(cashflow_df['date'])
        
        merged = pd.merge(
            income_df[['date', 'eps', 'weightedAverageShsOutDil', 'netIncome']],
            cashflow_df[['date', 'freeCashFlow', 'dividendsPaid']],
            on='date', how='inner'
        ).sort_values('date').tail(10)
        
        if merged.empty or 'dividendsPaid' not in merged.columns:
            return None
        
        # Calculate per-share metrics
        merged['fcfPerShare'] = merged['freeCashFlow'] / merged['weightedAverageShsOutDil']
        merged['divPerShare'] = merged['dividendsPaid'].abs() / merged['weightedAverageShsOutDil']
        merged['payoutRatio'] = merged.apply(
            lambda x: x['dividendsPaid'].abs() / x['netIncome'] if x['netIncome'] > 0 else 0, axis=1
        )
        
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        
        fig.add_trace(go.Scatter(
            x=merged['date'], y=merged['eps'],
            mode='lines+markers', name='EPS',
            line=dict(color='#636EFA', width=2)
        ), secondary_y=False)
        
        fig.add_trace(go.Scatter(
            x=merged['date'], y=merged['fcfPerShare'],
            mode='lines+markers', name='FCF/Share',
            line=dict(color='#00CC96', width=2, dash='dot')
        ), secondary_y=False)
        
        fig.add_trace(go.Bar(
            x=merged['date'], y=merged['divPerShare'],
            name='Dividend/Share', marker_color='#AB63FA', opacity=0.6
        ), secondary_y=False)
        
        fig.add_trace(go.Scatter(
            x=merged['date'], y=merged['payoutRatio'],
            mode='lines', name='Payout Ratio',
            line=dict(color='#EF553B', width=1)
        ), secondary_y=True)
        
        title = "Dividend Sustainability"
        if company_name:
            title = f"{company_name}: {title}"
        
        fig.update_layout(
            title=dict(text=title, font=dict(size=18)),
            height=450,
            width=900,
            template='plotly_white',
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            margin=dict(l=60, r=60, t=80, b=60)
        )
        fig.update_yaxes(title_text="Per Share ($)", secondary_y=False)
        fig.update_yaxes(title_text="Payout Ratio", tickformat=".0%", secondary_y=True)
        
        return fig
    except Exception as e:
        print(f"  ⚠️  Error creating dividend sustainability chart: {e}")
        return None


# =============================================================================
# Chart Export and Generation
# =============================================================================

def save_chart_as_image(fig: go.Figure, filepath: str) -> bool:
    """Save a Plotly figure as a PNG image."""
    try:
        # Ensure parent directory exists
        Path(filepath).parent.mkdir(parents=True, exist_ok=True)
        fig.write_image(filepath, scale=2)  # 2x scale for retina
        return True
    except Exception as e:
        print(f"  ⚠️  Error saving chart to {filepath}: {e}")
        print("     Make sure 'kaleido' is installed: pip install kaleido")
        return False


def generate_charts(ticker: str, ticker_data: 'TickerData', output_dir: str = ".", 
                    story_strategy: str = "", use_o3_selection: bool = True) -> dict:
    """
    Generate charts for a ticker using intelligent o3 selection.
    Returns a dict with chart info for inclusion in the blog post.
    
    This is the main entry point for Fortusight's chart generation system.
    """
    charts = {}
    company_name = ticker_data.company_name or ticker
    
    print(f"\n📊 Fetching financial data for chart analysis...")
    
    # Fetch comprehensive financial data
    financial_data = fetch_financial_data_for_charts(ticker)
    dcf_data = ticker_data.valuation.get('dcf_results', {})
    
    # Analyze data to understand what's available and notable
    analysis = analyze_financial_data_for_chart_selection(financial_data, dcf_data)
    
    # Debug: Show what data we have and what charts are available
    price_history = financial_data.get('price_history', {})
    price_count = len(price_history.get('historical', price_history.get('data', [])))
    
    print(f"\n📋 Data availability:")
    print(f"   - Income statement: {'✓' if financial_data.get('income_statement') else '✗'} ({len(financial_data.get('income_statement', []))} records)")
    print(f"   - Balance sheet: {'✓' if financial_data.get('balance_sheet') else '✗'} ({len(financial_data.get('balance_sheet', []))} records)")
    print(f"   - Cash flow: {'✓' if financial_data.get('cash_flow') else '✗'} ({len(financial_data.get('cash_flow', []))} records)")
    print(f"   - Ratios: {'✓' if financial_data.get('ratios') else '✗'} ({len(financial_data.get('ratios', []))} records)")
    print(f"   - Price history: {'✓' if price_count > 0 else '✗'} ({price_count} days)")
    print(f"   - DCF data: {'✓' if dcf_data else '✗'}")
    print(f"\n📊 Available charts for o3 selection: {analysis.get('available_charts', [])}")
    if analysis.get('notable_trends'):
        print(f"📈 Notable trends: {analysis.get('notable_trends', [])[:3]}")
    
    # Use o3 to select the most relevant charts
    if use_o3_selection and analysis.get('available_charts'):
        selected_charts = select_charts_with_o3(analysis, story_strategy)
    else:
        # Default selection if o3 not used
        selected_charts = [
            {'chart_id': 'historical_financials', 'reason': 'Shows business trajectory'},
            {'chart_id': 'scenario_comparison', 'reason': 'Core valuation visual'},
        ]
    
    # Create output directory for charts
    charts_dir = Path(output_dir) / f"{ticker.lower()}_charts"
    charts_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"\n📊 Generating selected charts...")
    
    # Chart creation mapping
    chart_creators = {
        'scenario_comparison': lambda: create_scenario_comparison_chart(dcf_data, company_name),
        'eps_projections': lambda: create_eps_growth_chart(dcf_data, company_name),
        'historical_price': lambda: create_historical_price_chart(
            financial_data.get('price_history', {}), company_name),
        'historical_financials': lambda: create_historical_financials_chart(
            financial_data.get('income_statement', []), company_name),
        'performance_metrics': lambda: create_performance_metrics_chart(
            financial_data.get('ratios', []), financial_data.get('income_statement', []), company_name),
        'shares_outstanding': lambda: create_shares_outstanding_chart(
            financial_data.get('income_statement', []), company_name),
        'debt_vs_fcf': lambda: create_debt_vs_fcf_chart(
            financial_data.get('balance_sheet', []), financial_data.get('cash_flow', []), company_name),
        'cash_vs_debt': lambda: create_cash_vs_debt_chart(
            financial_data.get('balance_sheet', []), company_name),
        'retained_earnings': lambda: create_retained_earnings_chart(
            financial_data.get('balance_sheet', []), company_name),
        'receivables_vs_revenue': lambda: create_receivables_vs_revenue_chart(
            financial_data.get('balance_sheet', []), financial_data.get('income_statement', []), company_name),
        'inventory_vs_revenue': lambda: create_inventory_vs_revenue_chart(
            financial_data.get('balance_sheet', []), financial_data.get('income_statement', []), company_name),
        'goodwill_vs_assets': lambda: create_goodwill_vs_assets_chart(
            financial_data.get('balance_sheet', []), company_name),
        'dividend_sustainability': lambda: create_dividend_sustainability_chart(
            financial_data.get('income_statement', []), financial_data.get('cash_flow', []), company_name),
    }
    
    # Generate each selected chart
    for selection in selected_charts:
        chart_id = selection.get('chart_id')
        if chart_id not in chart_creators:
            continue
        
        try:
            fig = chart_creators[chart_id]()
            if fig:
                filepath = str(charts_dir / f"{chart_id}.png")
                if save_chart_as_image(fig, filepath):
                    chart_meta = AVAILABLE_CHARTS.get(chart_id, {})
                    charts[chart_id] = {
                        'path': filepath,
                        'title': chart_meta.get('name', chart_id),
                        'description': chart_meta.get('description', ''),
                        'reason': selection.get('reason', ''),
                        'placement_section': selection.get('placement_section', ''),
                        'placement_instruction': selection.get('placement_instruction', selection.get('placement_hint', '')),
                        'placement_hint': selection.get('placement_hint', selection.get('placement_instruction', '')),
                        'figure': fig,  # Keep figure for Streamlit display
                        'markdown': f"![{chart_meta.get('name', chart_id)}]({filepath})"
                    }
                    print(f"  ✓ {chart_id}")
        except Exception as e:
            print(f"  ⚠️  Error creating {chart_id}: {e}")
    
    print(f"  📁 Charts saved to: {charts_dir}")
    
    # Store analysis for context
    ticker_data.chart_analysis = analysis
    
    return charts


def generate_charts_simple(ticker: str, ticker_data: 'TickerData', output_dir: str = ".") -> dict:
    """
    Generate charts without o3 selection (for backwards compatibility).
    """
    return generate_charts(ticker, ticker_data, output_dir, use_o3_selection=False)


# =============================================================================
# Post-processing Utilities
# =============================================================================

def replace_chart_placeholders(content: str, charts: dict, output_dir: str = ".") -> str:
    """Replace chart placeholders with actual markdown image references."""
    if not charts:
        return content
    
    for chart_key, chart_info in charts.items():
        placeholder = f"[CHART: {chart_key}]"
        # Use relative path from output directory
        rel_path = chart_info['path']
        # Create proper markdown image
        replacement = f"\n\n![{chart_info['title']}]({rel_path})\n*{chart_info['description']}*\n"
        content = content.replace(placeholder, replacement)
    
    return content


def create_chart_upload_instructions(charts: dict) -> str:
    """Create instructions for uploading charts to Substack."""
    if not charts:
        return ""
    
    instructions = [
        "\n---",
        "\n## 📊 Chart Upload Instructions for Substack",
        "\nThe following chart images have been generated. To include them in your Substack post:",
        "\n1. Open Substack's post editor",
        "2. Place your cursor where you want each chart",
        "3. Click the '+' button and select 'Image'",
        "4. Upload the corresponding image file",
        "\n**Generated Charts:**\n"
    ]
    
    for chart_key, chart_info in charts.items():
        instructions.append(f"- **{chart_info['title']}**")
        instructions.append(f"  - File: `{chart_info['path']}`")
        instructions.append(f"  - Best placed: {_get_placement_hint(chart_key)}")
        instructions.append("")
    
    return "\n".join(instructions)


def _get_placement_hint(chart_key: str) -> str:
    """Get a hint for where to place each chart type."""
    hints = {
        'scenario_comparison': "In the valuation section, when discussing expected returns",
        'historical_financials': "Early in the article, when introducing the company's track record",
        'eps_projections': "When discussing future earnings potential or scenario analysis"
    }
    return hints.get(chart_key, "Where it adds the most value to the narrative")
