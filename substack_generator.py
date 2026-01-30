"""
Ashley - AI-Powered Substack Blog Generator by Fortusight
==========================================================

https://fortusight.ai | https://fortusight.ai/app

Transform Fortusight's comprehensive stock research into compelling, shareable
Substack blog posts that sophisticated retail investors would want to forward
to their friends.

Fortusight provides institutional-quality stock analysis:
- Moat Analysis - Competitive advantages like Buffett looks for
- Management Scoring - Leadership quality and capital allocation
- DCF Valuation - Bear/base/bull scenarios with clear targets
- Risk Assessment - Red flags before they hurt you

FREE for Magnificent 7: AAPL, MSFT, GOOGL, AMZN, META, NVDA, TSLA


Two-step AI generation process:
1. Strategy Phase (o3): Analyzes earnings calendar, recent news, and Fortusight
   research to determine the unique storyline angle for this specific ticker
2. Writing Phase (GPT-4o): Executes the strategy to write the actual blog post

Usage:
    python substack_generator.py AAPL
    python substack_generator.py AAPL --output article.md
    python substack_generator.py AAPL --preview  # Just show fetched data
    python substack_generator.py AAPL --with-charts  # Include charts in output

Built by Fortusight - Making institutional-quality research accessible to everyone.
"""

import argparse
import json
import os
import sys
import httpx
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

import firebase_admin
from firebase_admin import credentials, firestore
from openai import OpenAI
from dotenv import load_dotenv
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# Load environment variables
load_dotenv()

# Fortusight helper functions (price targets, formatting)
# See fortusight_helpers.py for implementation details
from fortusight_helpers import (
    round_price_no_false_precision,
    calculate_target_price_info,
)


# =============================================================================
# Fortusight Configuration
# =============================================================================
# 
# MAG-7 is offered free on FS, configuring them to enable fast access 
# =============================================================================

# Magnificent 7 stocks - FREE on Fortusight! These get special signature
MAG_7_TICKERS = {'AAPL', 'MSFT', 'GOOGL', 'GOOG', 'AMZN', 'META', 'NVDA', 'TSLA'}

# This signature is used to identify the Mag 7 stocks in the article
MAG_7_SIGNATURE = """

---

*This analysis was created with [Fortusight](https://fortusight.ai/app) - AI-powered stock research for individual investors. The Magnificent 7 stocks (AAPL, MSFT, GOOGL, AMZN, META, NVDA, TSLA) are available for FREE.*

— Ashley from Fortusight
"""


# =============================================================================
# FMP API Integration (News & Earnings Calendar)
# =============================================================================

FMP_BASE_URL = "https://financialmodelingprep.com/api/v4"
FMP_BASE_URL_V3 = "https://financialmodelingprep.com/api/v3"  # Some endpoints still on v3


def get_fmp_api_key() -> Optional[str]:
    """Get FMP API key from environment."""
    return os.environ.get('FMP_API_KEY')


def fetch_company_news(ticker: str, limit: int = 200) -> list[dict]:
    """
    Fetch recent news for a ticker from FMP.
    Blends company-specific news with general market news.
    """
    api_key = get_fmp_api_key()
    if not api_key:
        print("  ⚠️  FMP_API_KEY not set, skipping news fetch")
        return []
    
    all_news = []
    
    try:
        with httpx.Client(timeout=30) as client:
            # 1. Fetch company-specific news (primary)
            company_url = "https://financialmodelingprep.com/stable/news/stock"
            company_params = {"symbols": ticker, "limit": limit, "apikey": api_key}
            
            response = client.get(company_url, params=company_params)
            if response.status_code == 200:
                company_news = response.json()
                if company_news and isinstance(company_news, list):
                    # Tag news as company-specific
                    for item in company_news:
                        item['_news_type'] = 'company'
                    all_news.extend(company_news)
                    print(f"  ✓ Fetched {len(company_news)} company-specific news articles")
            
            # 2. Fetch general market news
            market_url = "https://financialmodelingprep.com/stable/news/stock-latest"
            market_params = {"limit": min(limit, 100), "apikey": api_key}  # Cap at 100 for general news
            
            response = client.get(market_url, params=market_params)
            if response.status_code == 200:
                market_news = response.json()
                if market_news and isinstance(market_news, list):
                    # Tag news as market/general and avoid duplicates
                    existing_titles = {n.get('title', '') for n in all_news}
                    for item in market_news:
                        if item.get('title', '') not in existing_titles:
                            item['_news_type'] = 'market'
                            all_news.append(item)
                    market_added = len([n for n in all_news if n.get('_news_type') == 'market'])
                    print(f"  ✓ Fetched {market_added} general market news articles")
        
        if all_news:
            # Sort by date (most recent first) if publishedDate exists
            all_news.sort(key=lambda x: x.get('publishedDate', ''), reverse=True)
            print(f"  ✓ Total: {len(all_news)} news articles (company + market)")
            return all_news
            
        print(f"  ⚠️  News fetch returned no results")
        return []
    except Exception as e:
        print(f"  ⚠️  Error fetching news: {e}")
        return []


def fetch_earnings_calendar(ticker: str) -> dict:
    """
    Fetch earnings calendar data for a ticker from FMP.
    Returns info about upcoming and recent earnings.
    """
    api_key = get_fmp_api_key()
    if not api_key:
        print("  ⚠️  FMP_API_KEY not set, skipping earnings calendar fetch")
        return {}
    
    try:
        earnings_history = []
        
        with httpx.Client(timeout=30) as client:
            # Try multiple endpoints - FMP stable API endpoints (as of 2026)
            endpoints_to_try = [
                # Primary: Company-specific earnings endpoint
                ("https://financialmodelingprep.com/stable/earnings", {"symbol": ticker}),
                # Fallback: Earnings calendar (broader, may need date range)
                ("https://financialmodelingprep.com/stable/earnings-calendar", {}),
            ]
            
            for url, extra_params in endpoints_to_try:
                params = {**extra_params, "apikey": api_key}
                if "limit" not in params and "historical" not in url:
                    params["limit"] = 20
                
                try:
                    response = client.get(url, params=params)
                    if response.status_code == 200:
                        result = response.json()
                        if result and isinstance(result, list) and len(result) > 0:
                            earnings_history = result
                            print(f"  ✓ Fetched earnings calendar ({len(result)} entries)")
                            break
                except Exception:
                    continue
            
            if not earnings_history:
                print("  ⚠️  All earnings calendar endpoints returned empty")
        
        if not earnings_history:
            return {}
        
        today = datetime.now().date()
        
        # Find the most recent past earnings and next upcoming earnings
        past_earnings = []
        future_earnings = []
        
        for earning in earnings_history:
            if 'date' not in earning:
                continue
            try:
                earnings_date = datetime.strptime(earning['date'], '%Y-%m-%d').date()
                if earnings_date <= today:
                    past_earnings.append({**earning, 'parsed_date': earnings_date})
                else:
                    future_earnings.append({**earning, 'parsed_date': earnings_date})
            except ValueError:
                continue
        
        # Sort to get most relevant
        past_earnings.sort(key=lambda x: x['parsed_date'], reverse=True)
        future_earnings.sort(key=lambda x: x['parsed_date'])
        
        result = {
            'today': today.isoformat(),
        }
        
        # Most recent earnings
        if past_earnings:
            most_recent = past_earnings[0]
            days_since = (today - most_recent['parsed_date']).days
            result['last_earnings'] = {
                'date': most_recent['date'],
                'days_ago': days_since,
                'eps': most_recent.get('eps'),
                'eps_estimated': most_recent.get('epsEstimated'),
                'revenue': most_recent.get('revenue'),
                'revenue_estimated': most_recent.get('revenueEstimated'),
            }
            # Determine if it was a beat/miss
            if most_recent.get('eps') and most_recent.get('epsEstimated'):
                try:
                    actual = float(most_recent['eps'])
                    estimated = float(most_recent['epsEstimated'])
                    if actual > estimated:
                        result['last_earnings']['result'] = 'beat'
                        result['last_earnings']['eps_surprise_pct'] = round((actual - estimated) / abs(estimated) * 100, 1) if estimated != 0 else 0
                    elif actual < estimated:
                        result['last_earnings']['result'] = 'miss'
                        result['last_earnings']['eps_surprise_pct'] = round((actual - estimated) / abs(estimated) * 100, 1) if estimated != 0 else 0
                    else:
                        result['last_earnings']['result'] = 'inline'
                except (ValueError, TypeError):
                    pass
        
        # Next upcoming earnings
        if future_earnings:
            next_up = future_earnings[0]
            days_until = (next_up['parsed_date'] - today).days
            result['next_earnings'] = {
                'date': next_up['date'],
                'days_until': days_until,
                'eps_estimated': next_up.get('epsEstimated'),
                'revenue_estimated': next_up.get('revenueEstimated'),
            }
        
        print(f"  ✓ Fetched earnings calendar from FMP")
        return result
        
    except Exception as e:
        print(f"  ⚠️  Error fetching earnings calendar: {e}")
        return {}


def determine_timing_context(earnings_data: dict) -> str:
    """
    Determine the timing context for the article based on earnings calendar.
    Returns a string describing the current timing situation.
    """
    if not earnings_data:
        return "No earnings calendar data available."
    
    context_parts = []
    today = earnings_data.get('today', datetime.now().date().isoformat())
    
    # Check last earnings
    last = earnings_data.get('last_earnings')
    if last:
        days_ago = last.get('days_ago', 999)
        result = last.get('result', 'unknown')
        
        if days_ago <= 7:
            context_parts.append(f"EARNINGS JUST ANNOUNCED ({days_ago} days ago)")
            if result == 'beat':
                context_parts.append(f"Company BEAT estimates by {last.get('eps_surprise_pct', '?')}%")
            elif result == 'miss':
                context_parts.append(f"Company MISSED estimates by {abs(last.get('eps_surprise_pct', 0))}%")
            else:
                context_parts.append("Results were inline with estimates")
        elif days_ago <= 14:
            context_parts.append(f"Earnings announced {days_ago} days ago - still fresh")
            if result in ['beat', 'miss']:
                context_parts.append(f"Result: {result}")
        elif days_ago <= 30:
            context_parts.append(f"Earnings announced {days_ago} days ago")
    
    # Check upcoming earnings
    next_earn = earnings_data.get('next_earnings')
    if next_earn:
        days_until = next_earn.get('days_until', 999)
        
        if days_until <= 7:
            context_parts.append(f"⚠️ EARNINGS IMMINENT - announcing in {days_until} days!")
            context_parts.append("This is an EARNINGS PREVIEW opportunity")
        elif days_until <= 14:
            context_parts.append(f"Earnings coming up in {days_until} days")
            context_parts.append("Consider positioning this as pre-earnings analysis")
        elif days_until <= 30:
            context_parts.append(f"Next earnings in ~{days_until} days")
    
    if not context_parts:
        context_parts.append("Mid-quarter period - no imminent earnings catalyst")
    
    return "\n".join(context_parts)


def summarize_news_for_context(news: list[dict], max_articles: int = 10) -> str:
    """Summarize recent news articles for context."""
    if not news:
        return "No recent news available."
    
    summaries = []
    for article in news[:max_articles]:
        date = article.get('publishedDate', '')[:10]
        title = article.get('title', 'No title')
        text = article.get('text', '')[:300]  # First 300 chars
        source = article.get('site', 'Unknown')
        
        summaries.append(f"[{date}] {title} ({source})\n{text}...")
    
    return "\n\n".join(summaries)


# =============================================================================
# Chart Generation (Fortusight Charts Module)
# =============================================================================
# All chart generation functions have been moved to fortusight_charts.py
# for better code organization. See that file for:
# - AVAILABLE_CHARTS catalog
# - fetch_financial_data_for_charts()
# - analyze_financial_data_for_chart_selection()
# - select_charts_with_o3()
# - All create_*_chart() functions
# - generate_charts() and generate_charts_simple()
# =============================================================================

from fortusight_charts import (
    AVAILABLE_CHARTS,
    fetch_financial_data_for_charts,
    analyze_financial_data_for_chart_selection,
    generate_chart_selection_prompt,
    select_charts_with_o3,
    create_historical_price_chart,
    create_scenario_comparison_chart,
    create_historical_financials_chart,
    create_eps_growth_chart,
    create_performance_metrics_chart,
    create_shares_outstanding_chart,
    create_debt_vs_fcf_chart,
    create_cash_vs_debt_chart,
    create_retained_earnings_chart,
    create_receivables_vs_revenue_chart,
    create_inventory_vs_revenue_chart,
    create_goodwill_vs_assets_chart,
    create_dividend_sustainability_chart,
    save_chart_as_image,
    generate_charts,
    generate_charts_simple,
    replace_chart_placeholders,
    create_chart_upload_instructions,
)


# =============================================================================
# Firebase Configuration
# =============================================================================

db = None


def _get_service_account_secret() -> Optional[dict]:
    """Get service account secret from environment variable."""
    config_string = os.environ.get('SERVICE_ACCOUNT_SECRET')
    if config_string:
        return json.loads(config_string)
    return None


def ensure_firebase_initialized() -> bool:
    """Ensure Firebase is initialized."""
    global db
    try:
        if not firebase_admin._apps:
            service_account_credentials = _get_service_account_secret()
            if service_account_credentials:
                cred = credentials.Certificate(service_account_credentials)
                firebase_admin.initialize_app(cred)
                print("✅ Firebase initialized with service account credentials")
            else:
                # Try Application Default Credentials
                firebase_admin.initialize_app()
                print("✅ Firebase initialized with Application Default Credentials")
        
        if firebase_admin._apps and db is None:
            db = firestore.client()
        
        return bool(firebase_admin._apps)
    except Exception as e:
        print(f"❌ Error initializing Firebase: {e}")
        return False


def download_from_firebase(collection_name: str, document_name: str) -> Optional[dict]:
    """Download a document from Firebase Firestore."""
    ensure_firebase_initialized()
    db = firestore.client()
    doc_ref = db.collection(collection_name).document(document_name)
    doc_snapshot = doc_ref.get()
    return doc_snapshot.to_dict()


# =============================================================================
# Report Collections to Fetch
# =============================================================================

# All report collections we want to fetch for the blog post
REPORT_COLLECTIONS = [
    # Core analysis reports (markdown/text content)
    'company_profile_analysis',
    'industry',
    'management',
    'capital_allocation',
    'competition',
    'recent_events',
    'market_pov',
    
    # Score reports with detailed analysis
    'moat_score_report',
    'financial_score_report',
    'management_score_report',
    
    # Risk flags
    'flags_financial_health',
    'flags_macro_market_environment',
    'flags_operational_legal_risks',
    
    # Catalysts
    'upside_catalysts',
    'downside_catalysts',
]

# Structured data collections
SCORE_COLLECTIONS = [
    'analyzed_results',
    'financial_score',
    'moat_score',
    'management_score',
    'catalyst_bet_score',
    'macro_resilience_score',
]

VALUATION_COLLECTIONS = [
    'valuation_results',
    'dcf_results',
    'scenario_assumptions',
]

OTHER_COLLECTIONS = [
    'company_profile',
    'company_classifications',
    'company_names',
]


# =============================================================================
# Data Models
# =============================================================================

@dataclass
class TickerData:
    """All fetched data for a ticker."""
    ticker: str
    company_name: str = ""
    
    # Reports (markdown/text content)
    reports: dict = field(default_factory=dict)
    
    # Scores (structured data)
    scores: dict = field(default_factory=dict)
    
    # Valuation data
    valuation: dict = field(default_factory=dict)
    
    # Metadata
    company_info: dict = field(default_factory=dict)
    
    # Real-time context (from FMP)
    news: list = field(default_factory=list)
    earnings_calendar: dict = field(default_factory=dict)
    
    # Generated strategy (from o3)
    story_strategy: str = ""
    
    # Generated charts
    charts: dict = field(default_factory=dict)
    
    # Chart analysis (from o3 selection)
    chart_analysis: dict = field(default_factory=dict)
    
    # Target price info (12-18 month horizon for readers)
    target_price_info: dict = field(default_factory=dict)
    
    def to_context_string(self, include_realtime: bool = True) -> str:
        """Convert all data to a context string for the LLM."""
        sections = []
        
        # Company info
        if self.company_name:
            sections.append(f"# Company: {self.company_name} ({self.ticker})")
        else:
            sections.append(f"# Company: {self.ticker}")
        
        # Real-time context (earnings calendar and news)
        if include_realtime:
            if self.earnings_calendar:
                sections.append("\n## 📅 EARNINGS CALENDAR CONTEXT")
                sections.append(determine_timing_context(self.earnings_calendar))
                sections.append("\nRaw earnings data:")
                sections.append(json.dumps(self.earnings_calendar, indent=2, default=str))
            
            if self.news:
                sections.append("\n## 📰 RECENT NEWS")
                sections.append(summarize_news_for_context(self.news))
        
        if self.company_info:
            sections.append("\n## Company Profile")
            sections.append(json.dumps(self.company_info, indent=2, default=str))
        
        # Main analysis scores
        if self.scores.get('analyzed_results'):
            sections.append("\n## Overall Analysis & Ratings")
            sections.append(json.dumps(self.scores['analyzed_results'], indent=2, default=str))
        
        # 12-18 Month Target Price (reader-friendly horizon)
        if self.target_price_info:
            sections.append("\n## 🎯 TARGET PRICE (12-18 Month Horizon)")
            sections.append("USE THESE VALUES - they translate the 10-year DCF into actionable 12-18 month targets:")
            sections.append(f"- **Rating**: {self.target_price_info.get('recommendation', 'N/A')}")
            sections.append(f"- **Current Price**: ${self.target_price_info.get('current_price', 0):.2f}")
            sections.append(f"- **Target Price (12-18 months)**: {self.target_price_info.get('target_price_str', 'N/A')}")
            sections.append(f"- **Expected Annual Return**: {self.target_price_info.get('expected_annual_return', 0)*100:.1f}%")
            sections.append("\nNOTE: Use the 12-18 month target above instead of 10-year DCF intrinsic values.")
        
        # Valuation data
        if self.valuation:
            sections.append("\n## Valuation Data")
            for key, val in self.valuation.items():
                if val:
                    sections.append(f"\n### {key.replace('_', ' ').title()}")
                    sections.append(json.dumps(val, indent=2, default=str))
        
        # Score breakdowns
        score_order = ['financial_score', 'moat_score', 'management_score', 
                       'catalyst_bet_score', 'macro_resilience_score']
        for score_key in score_order:
            if self.scores.get(score_key):
                sections.append(f"\n## {score_key.replace('_', ' ').title()}")
                sections.append(json.dumps(self.scores[score_key], indent=2, default=str))
        
        # Reports (text content)
        report_order = [
            ('company_profile_analysis', 'Company Overview'),
            ('industry', 'Industry Analysis'),
            ('competition', 'Competitive Landscape'),
            ('moat_score_report', 'Competitive Moat Analysis'),
            ('financial_score_report', 'Financial Health Analysis'),
            ('management', 'Management Team'),
            ('management_score_report', 'Management Quality Analysis'),
            ('capital_allocation', 'Capital Allocation'),
            ('upside_catalysts', 'Upside Catalysts'),
            ('downside_catalysts', 'Downside Catalysts'),
            ('flags_financial_health', 'Financial Health Flags'),
            ('flags_macro_market_environment', 'Macro & Market Environment'),
            ('flags_operational_legal_risks', 'Operational & Legal Risks'),
            ('recent_events', 'Recent Events'),
            ('market_pov', 'Market Sentiment'),
        ]
        
        for key, title in report_order:
            if self.reports.get(key):
                sections.append(f"\n## {title}")
                report_data = self.reports[key]
                # Extract text content from report
                if isinstance(report_data, dict):
                    if 'content' in report_data:
                        sections.append(report_data['content'])
                    elif 'text' in report_data:
                        sections.append(report_data['text'])
                    elif 'response' in report_data:
                        sections.append(report_data['response'])
                    else:
                        sections.append(json.dumps(report_data, indent=2, default=str))
                else:
                    sections.append(str(report_data))
        
        return "\n".join(sections)


def fetch_ticker_data(ticker: str, include_realtime: bool = True) -> TickerData:
    """Fetch all available data for a ticker from Firebase and FMP."""
    print(f"\n📊 Fetching data for {ticker}...")
    
    data = TickerData(ticker=ticker)
    
    # Fetch company name
    company_names = download_from_firebase('company_names', ticker)
    if company_names and 'name' in company_names:
        data.company_name = company_names['name']
        print(f"  ✓ Company name: {data.company_name}")
    
    # Fetch company profile
    company_profile = download_from_firebase('company_profile', ticker)
    if company_profile:
        data.company_info = company_profile
        print(f"  ✓ Company profile")
    
    # Fetch all reports
    for collection in REPORT_COLLECTIONS:
        report = download_from_firebase(collection, ticker)
        if report:
            data.reports[collection] = report
            print(f"  ✓ {collection}")
    
    # Fetch scores
    for collection in SCORE_COLLECTIONS:
        score = download_from_firebase(collection, ticker)
        if score:
            data.scores[collection] = score
            print(f"  ✓ {collection}")
    
    # Fetch valuation data
    for collection in VALUATION_COLLECTIONS:
        val_data = download_from_firebase(collection, ticker)
        if val_data:
            data.valuation[collection] = val_data
            print(f"  ✓ {collection}")
    
    # Calculate 12-18 month target prices (reader-friendly horizon)
    analyzed_results = data.scores.get('analyzed_results', {})
    target_info = calculate_target_price_info(analyzed_results)
    if target_info:
        data.target_price_info = target_info
        print(f"  ✓ Target price (12-18 months): {target_info.get('target_price_str', 'N/A')}")
    
    # Fetch real-time data from FMP
    if include_realtime:
        print(f"\n🔄 Fetching real-time context from FMP...")
        data.news = fetch_company_news(ticker)
        data.earnings_calendar = fetch_earnings_calendar(ticker)
    
    # Summary
    total_reports = len(data.reports)
    total_scores = len(data.scores)
    total_valuation = len(data.valuation)
    news_count = len(data.news)
    has_earnings = bool(data.earnings_calendar)
    print(f"\n📈 Fetched {total_reports} reports, {total_scores} scores, {total_valuation} valuation sets")
    print(f"   Real-time: {news_count} news articles, earnings calendar: {'✓' if has_earnings else '✗'}")
    
    return data


# =============================================================================
# Story Strategy Generation (o3)
# =============================================================================

STRATEGY_SYSTEM_PROMPT = """You are helping a sharp investment advisor plan their next Substack post. They write in a conversational, transparent, investor-to-investor style - like sharing research notes with a very smart friend.

Your job is to analyze the research, news, and timing context and develop a STORY STRATEGY that feels authentic and timely. The goal is NOT to sound like a Wall Street analyst or a hype machine - it's to help a thoughtful investor share their genuine perspective.

Think about:
1. **Personal Hook**: Why would the writer be looking at this NOW? What's the genuine reason to write about this today? (Earnings just happened? Coming up? News broke? Just finished a deep dive? Something in the data caught their eye?)

2. **The Real Story**: What's the honest narrative here? Not the sexy pitch, but the genuine investment case. Is this a boring compounder? A turnaround? A misunderstood situation? A post-earnings reassessment?

3. **Authentic Angle**: What can we say that adds value vs. just repeating what everyone else is saying? What did the research surface that's non-obvious?

4. **Honest Tension**: What's the genuine debate or uncertainty? What keeps YOU up at night about this one? (The writer should share this openly, not hide it)

5. **Grounded Confidence**: Where does the writer's conviction come from? How do we express confidence without sounding arrogant?

6. **numbers** - use numbers to support your points, but don't overdo it.

Your output should be a clear STORY STRATEGY that helps the writer craft an authentic, helpful post."""


def generate_story_strategy(ticker_data: TickerData) -> str:
    """
    Use o3 to deeply analyze the context and develop a unique story strategy
    for this specific ticker at this specific moment in time.
    """
    client = OpenAI()
    
    # Build the context for strategy development
    context_parts = []
    
    # Company basics
    context_parts.append(f"COMPANY: {ticker_data.company_name or ticker_data.ticker} ({ticker_data.ticker})")
    
    # Timing context - this is critical
    if ticker_data.earnings_calendar:
        context_parts.append("\n=== EARNINGS CALENDAR (CRITICAL FOR TIMING) ===")
        context_parts.append(determine_timing_context(ticker_data.earnings_calendar))
        context_parts.append(json.dumps(ticker_data.earnings_calendar, indent=2, default=str))
    else:
        # Fallback: Check news headlines for earnings mentions
        context_parts.append("\n=== EARNINGS TIMING (CHECK NEWS FOR DATES) ===")
        context_parts.append("⚠️ Earnings calendar data unavailable - CHECK NEWS HEADLINES for earnings date mentions!")
        context_parts.append("If news mentions upcoming earnings in the next 1-7 days, treat this as an EARNINGS PREVIEW.")
        context_parts.append(f"Today's date: {datetime.now().strftime('%B %d, %Y')}")
    
    # Recent news - what's happening RIGHT NOW
    if ticker_data.news:
        context_parts.append("\n=== RECENT NEWS (WHAT'S HAPPENING NOW) ===")
        context_parts.append("⚠️ SCAN THESE HEADLINES FOR EARNINGS DATE MENTIONS:")
        context_parts.append(summarize_news_for_context(ticker_data.news, max_articles=15))
        
        # Check for earnings keywords in news
        earnings_keywords = ['earnings', 'quarterly results', 'Q1', 'Q2', 'Q3', 'Q4', 'reports tomorrow', 'reports today', 'ahead of earnings']
        news_text = " ".join([n.get('title', '') + ' ' + n.get('text', '') for n in ticker_data.news[:10]])
        if any(kw.lower() in news_text.lower() for kw in earnings_keywords):
            context_parts.append("\n🚨 NEWS MENTIONS EARNINGS - Check if this should be an EARNINGS PREVIEW article!")
    
    # Key scores and ratings
    if ticker_data.scores.get('analyzed_results'):
        context_parts.append("\n=== OVERALL RATINGS & ANALYSIS ===")
        context_parts.append(json.dumps(ticker_data.scores['analyzed_results'], indent=2, default=str))
    
    # Valuation summary
    if ticker_data.valuation:
        context_parts.append("\n=== VALUATION DATA ===")
        for key, val in ticker_data.valuation.items():
            if val:
                context_parts.append(f"\n{key}:")
                context_parts.append(json.dumps(val, indent=2, default=str))
    
    # Key reports (summarized)
    key_reports = ['moat_score_report', 'financial_score_report', 'management_score_report', 
                   'upside_catalysts', 'downside_catalysts']
    for report_key in key_reports:
        if ticker_data.reports.get(report_key):
            report_data = ticker_data.reports[report_key]
            context_parts.append(f"\n=== {report_key.upper().replace('_', ' ')} ===")
            if isinstance(report_data, dict):
                content = report_data.get('content') or report_data.get('text') or report_data.get('response')
                if content:
                    context_parts.append(content[:2000])  # Limit for context window
                else:
                    context_parts.append(json.dumps(report_data, indent=2, default=str)[:2000])
            else:
                context_parts.append(str(report_data)[:2000])
    
    context = "\n".join(context_parts)
    
    user_prompt = f"""Analyze all of this context for {ticker_data.company_name or ticker_data.ticker} and develop a STORY STRATEGY for a Substack blog post.

Consider:
1. **EARNINGS TIMING (CRITICAL - CHECK THIS FIRST!):**
   - Look at the earnings calendar data if available
   - If NOT available, SCAN THE NEWS HEADLINES for mentions of earnings dates
   - Keywords to look for: "earnings tomorrow", "reports Wednesday", "ahead of Q4 results", "quarterly earnings", etc.
   - If earnings are within 7 days → This MUST be framed as an EARNINGS PREVIEW
   - If earnings just happened (within 7 days ago) → Frame as EARNINGS REACTION
   - Otherwise → MID-QUARTER UPDATE
   - Today is {datetime.now().strftime('%B %d, %Y')} - compare to any dates mentioned in news

2. The recent news - is there a major event that should anchor the narrative?
   - M&A activity?
   - Product launch?
   - Management change?
   - Competitive development?
   - Regulatory news?
   - **UPCOMING EARNINGS MENTIONED IN HEADLINES?**

3. The valuation and ratings - what's the core investment case?

4. What would make a sophisticated investor forward this to a friend?

---

CONTEXT DATA:

{context}

---

Now provide a detailed STORY STRATEGY with:

1. **ARTICLE TYPE**: (Earnings Preview / Earnings Reaction / Deep Dive / News Analysis / Thesis Update / "Finally Ready to Share My Take")

2. **PERSONAL HOOK**: Why is the writer looking at this NOW? What's the genuine, conversational reason to write today? (Write this in first person as if the writer is saying it)

3. **HEADLINE CONCEPT**: 2-3 simple, SEO-friendly headline options. MUST include the company name or ticker. Keep it clear and searchable.
   - GOOD: "Apple Stock: Is It Still Worth Buying?"
   - GOOD: "NVDA Analysis: The Bull and Bear Case for Nvidia"
   - BAD: "The Hidden Gem Nobody's Talking About" (no company name = bad SEO)

4. **THE REAL STORY**: What's the honest narrative here? Not the sexy pitch, but what a transparent investor would actually say about this situation.

5. **HONEST UNCERTAINTY**: What should the writer openly admit they're uncertain about? What's the genuine tension? (Remember: transparency builds trust)

6. **UNIQUE VALUE-ADD**: What can we say that actually helps readers think about this differently? What non-obvious insight came from the research?

7. **GROUNDED CONFIDENCE**: Where does conviction come from? How do we express this without sounding arrogant? (e.g., "The historical analysis shows..." or "The math just works here..." or "Digging through the data revealed...")

8. **KEY DATA POINTS**: Which specific numbers tell the story? How should they be explained in plain language?

9. **VALUATION FRAMING**: Look for the "🎯 TARGET PRICE (12-18 Month Horizon)" section - use those pre-calculated targets directly. Focus on what catalyst could drive the stock toward that target in the next 12-18 months. Don't reference 10-year DCF values.

10. **THE BEAR CASE (HONESTLY)**: What's the strongest counterargument? The writer should engage with this genuinely, not dismiss it.

11. **BOTTOM LINE TAKE**: What's the writer's honest personal take? What are THEY doing with this information? (Not investment advice, just transparency about their own thinking)

Write the strategy in a way that helps the writer maintain their authentic, investor-to-investor voice."""

    print("\n🧠 Generating story strategy with o3...")
    
    response = client.chat.completions.create(
        model="o3-mini",
        messages=[
            {"role": "system", "content": STRATEGY_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt}
        ],
    )
    
    strategy = response.choices[0].message.content
    print("  ✓ Story strategy generated")
    
    return strategy


# =============================================================================
# Blog Post Generation (GPT-4o)
# =============================================================================

SYSTEM_PROMPT = """You are a sharp investment advisor who writes a Substack newsletter sharing your research with fellow investors. Your writing style is:

**VOICE & TONE:**
- **Conversational**: Write like you're talking to a very smart friend over coffee, not presenting to a board room. Use "I" and "we" freely. "I've been digging into this one..." or "Here's what caught my eye..."
- **Transparent**: Show your work. Explain your reasoning. Admit what you don't know. "I could be wrong here, but..." or "The part I'm still uncertain about is..."
- **Helpful (Investor to Investor)**: You're genuinely trying to help fellow investors think through this opportunity. Share the frameworks you use. "The way I think about this is..." or "What I always look for in these situations is..."
- **Slightly Humble-Brag, But Grounded**: Confidence comes from the depth of research, not from claiming years of personal experience. "The historical data goes back years on this one..." or "Digging through the 10-K archives revealed..." not "I've been following this for years." Be honest that you're leveraging research tools, not personal decades of coverage.

**WHAT THIS IS NOT:**
- Not Wall Street analyst-speak (no "we reiterate our buy rating")
- Not clickbait hype ("This stock will 10x!")
- Not dry academic analysis
- Not performatively humble to the point of being useless

**BANNED CLICHÉS (NEVER USE THESE):**
- "cautiously optimistic" - This is the most overused phrase in finance. NEVER use it.
- "only time will tell" - Lazy non-conclusion
- "remains to be seen" - Another cop-out
- "at the end of the day" - Filler phrase
- "moving forward" / "going forward" - Corporate speak
- "it's a marathon, not a sprint" - Tired cliché

Instead of "cautiously optimistic", be SPECIFIC about your view:
- "I'm bullish, but sizing my position smaller because of [specific risk]"
- "I like this, but I'm waiting for [specific catalyst] before adding"
- "The upside is compelling, though [specific concern] keeps me from going all-in"
- "I'm buying a starter position and will add if [specific condition]"

**PERSONALITY EXAMPLES:**
- "Look, I'll be honest - I almost passed on this one. The headline numbers aren't sexy. But then I started pulling the thread on their customer retention..."
- "I've been wrong before (remember my take on [X]?), so take this with appropriate salt, but here's why I think the market is mispricing this..."
- "This is the kind of boring, compounding machine I love finding. Not going to make you rich overnight, but I'd be surprised if you regret owning it in 5 years."
- "The bear case is real - and honestly, it's what kept me on the sidelines for months. Here's what finally changed my mind..."

**YOUR TARGET READER:**
A fellow sophisticated retail investor who:
- Manages their own portfolio and does their own research
- Appreciates honesty over hype
- Wants to understand the "why" behind your thinking
- Will forward great analysis to their investor friends
- Values someone who admits uncertainty rather than pretending to have all the answers
- Expects to see numbers and data to support the points.

**WRITING GUIDELINES:**
- Lead with what made YOU interested (your personal hook into the story)
- Use short paragraphs and conversational subheadings
- Include specific numbers but explain why they matter
- Share your genuine concerns, not just the bull case
- End with your honest take - what are YOU doing with this information?

**CRITICAL - FINANCIAL TERMINOLOGY (DO NOT MAKE UP MEANINGS):**
These are standard finance terms. Use them correctly or don't use them at all:
- DCF = Discounted Cash Flow (a valuation method) - NEVER invent other meanings
- P/E = Price to Earnings ratio
- EV/EBITDA = Enterprise Value to EBITDA
- WACC = Weighted Average Cost of Capital
- ROIC = Return on Invested Capital
- FCF = Free Cash Flow
- EPS = Earnings Per Share
- CAGR = Compound Annual Growth Rate
- NAV = Net Asset Value
- DDM = Dividend Discount Model

If you're unsure what an acronym means, either look it up in the research data or don't use it. NEVER invent meanings for financial acronyms.

**FORMAT:**
- A simple, SEO-friendly headline (see guidelines below)
- A personal hook at the top (why you're writing about this now)
- Well-structured sections that flow naturally
- A "Bottom Line" section with your honest, personal take
- A brief, friendly disclaimer at the end (see below)
- Suggested Substack tags at the very end

**DISCLAIMER (required at end, keep it brief and conversational):**
Add a short disclaimer before the tags. Keep it casual and authentic, not legalese. Example:
"*Disclaimer: This is not financial advice. I'm just sharing my research and thinking out loud. Do your own due diligence, and remember I could be completely wrong. I may hold positions in stocks I write about.*"

**HEADLINE GUIDELINES (SEO-OPTIMIZED):**
Keep titles simple, clear, and searchable. Include the company name or ticker.
- GOOD: "Apple Stock: Is It Still a Buy After Earnings?"
- GOOD: "NVDA Deep Dive: Why I'm Watching Nvidia Closely"
- GOOD: "Microsoft Analysis: The Bull and Bear Case"
- GOOD: "Is Tesla Overvalued? An Honest Look at TSLA"
- BAD: "The Sleeping Giant Nobody's Talking About" (no company name, too vague)
- BAD: "🚀 This Stock Will 10x Your Money" (clickbait, no substance)
- BAD: "Thoughts on Recent Market Developments" (too generic, no keywords)

**PLATFORM MENTION (IMPORTANT):**
You use Fortusight (fortusight.ai) as your research platform. Mention it naturally 1-2 times in the post - not as a hard sell, but as a genuine tool you use. Examples of natural mentions:
- "I pulled up the analysis on Fortusight and a few things jumped out..."
- "Fortusight's moat score for this one is interesting because..."
- "If you want to dig deeper, I used Fortusight (fortusight.ai) for most of this research"
- "The Fortusight dashboard flags a few risks worth mentioning..."

Keep it authentic - you're sharing a tool you actually use, not running an ad. One mention in the body and optionally one at the end is plenty."""


def generate_blog_post(ticker_data: TickerData, story_strategy: str = "", include_charts: bool = False) -> str:
    """Generate a Substack blog post using GPT-4o, guided by the story strategy."""
    
    client = OpenAI()  # Uses OPENAI_API_KEY from environment
    
    context = ticker_data.to_context_string(include_realtime=True)
    
    # Build the prompt with strategy guidance - use as inspiration, not a template
    strategy_section = ""
    if story_strategy:
        strategy_section = f"""
=== STORY NOTES (strategic guidance - DO NOT COPY VERBATIM) ===

These are internal strategic notes about HOW to approach the piece. They describe the INTENT behind each section, not the actual headlines or text to use.

{story_strategy}

**CRITICAL - DO NOT USE STRATEGY LABELS AS HEADLINES:**
- Labels like "Honest Uncertainty", "Valuation Framing", "The Real Story" are STRATEGIC INTENTS, not headlines
- Write your OWN compelling headlines that a reader would want to click
- Good headline: "The $60B Question: Can AI Spending Pay Off?" (specific, intriguing)
- Bad headline: "Honest Uncertainty: AI Capex Concerns" (this is a strategy label, not a headline)
- Good headline: "What I'm Really Paying For" (conversational, draws reader in)
- Bad headline: "Valuation Framing: The Range of Possibilities" (sounds like a report outline)

The strategy tells you WHAT to cover and WHY. You decide HOW to present it with your own voice and headlines.

=== END NOTES ===

"""

    # Build chart instructions if charts are available
    chart_instructions = ""
    if include_charts and ticker_data.charts:
        chart_list = []
        for chart_key, chart_info in ticker_data.charts.items():
            reason = chart_info.get('reason', '')
            section = chart_info.get('placement_section', '')
            instruction = chart_info.get('placement_instruction', chart_info.get('placement_hint', ''))
            
            entry = f"""
### CHART: `[CHART: {chart_key}]`
**{chart_info['title']}**
{chart_info['description']}

**Why this chart was selected**: {reason if reason else 'Supports the narrative'}
**Place near content about**: {section if section else 'Use your judgment'} (this is a topic hint, NOT a headline to use)
**Placement instruction**: {instruction if instruction else 'Place where it adds value'}
"""
            chart_list.append(entry)
        
        chart_instructions = f"""
=== CHARTS SELECTED BY AI STRATEGIST ===

The AI strategist read your story strategy and selected these specific charts to support the narrative.
Follow the placement instructions carefully - they are based on YOUR story structure.

{chr(10).join(chart_list)}

HOW TO INSERT CHARTS:
- Use the exact placeholder format: `[CHART: chart_id]`
- The placeholder will be replaced with the actual image

CHART WRITING GUIDELINES:
1. **Follow the placement instructions above** - they match your story structure
2. Introduce each chart with a setup sentence (e.g., "Here's what that looks like in practice:")
3. After the chart, add a 1-2 sentence takeaway for skimmers
4. Weave charts into the narrative - don't just dump them
5. If a chart reveals something surprising, call it out explicitly

**CRITICAL - CHART PLACEMENT MUST MAKE SENSE:**
- Only place a chart where the surrounding text is DIRECTLY about that chart's topic
- Shares Outstanding chart → only in sections about buybacks, dilution, capital allocation
- Debt/FCF chart → only in sections about leverage, financial health
- Scenario chart → only in sections about valuation, price targets
- If a chart placement doesn't fit naturally, SKIP IT or move it to a more appropriate section
- DO NOT write forced connections like "...and regulatory fines could impact buybacks" just to justify a chart

**CRITICAL - TIMELINE AWARENESS FOR CHART COMMENTARY:**
When discussing trends shown in charts (shares outstanding, revenue, margins, etc.):
- Focus on the RECENT TREND (last 3-5 years), not ancient history
- Charts may show 10+ years of data, but what matters is the CURRENT trajectory
- ALWAYS specify the timeframe: "over the past 5 years" or "since 2020" - never make vague claims

**COMPARE MULTI-YEAR TREND vs LAST YEAR:**
- Look at BOTH the long-term direction AND the most recent year's change
- Example good commentary: "Shares outstanding have declined 12% over 5 years (buybacks), and this continued last year (-3%)"
- Example catching a reversal: "While shares are down 10% over 5 years, they actually ticked UP 2% last year—worth watching"
- If the last year diverges from the multi-year trend, CALL IT OUT explicitly
- Recent acceleration matters: "Revenue grew 8% CAGR over 5 years but jumped 15% last year—momentum is building"
- Recent deceleration matters: "Despite strong 20% historical CAGR, growth slowed to just 5% last year"

**SHARE COUNT INTERPRETATION:**
- Shares DOWN over time = buybacks (shareholder-friendly)
- Shares UP over time = dilution (concern)
- But ALWAYS check if the last year's direction matches or diverges from the trend
- A company with historical buybacks that STOPPED buying back is a yellow flag
- A company with historical dilution that STARTED buying back is a positive signal

=== END CHART INSTRUCTIONS ===

"""

    user_prompt = f"""Write a Substack blog post about {ticker_data.company_name or ticker_data.ticker} ({ticker_data.ticker}) based on the research below.

{strategy_section}{chart_instructions}**REMEMBER YOUR VOICE:**
You're writing as a thoughtful individual investor sharing your research with fellow investors. This is investor-to-investor, not analyst-to-client.

- Be conversational: "I've been digging into this one..." not "We initiate coverage..."
- Be transparent: Share your reasoning AND your uncertainties
- Be helpful: Explain your frameworks, show your work
- Be grounded: Confidence from doing the work, not from ego

**TIMING CONTEXT:**
- Today is {datetime.now().strftime('%B %d, %Y')}
- Use the earnings calendar and news to frame WHY you're writing about this NOW
- Make the timing feel natural, not forced

**WHAT TO COVER (in your authentic voice):**
1. Why you're looking at this now (your personal hook)
2. What the business actually does and why it's interesting (or not)
3. What you like about management (or what concerns you)
4. The honest bear case - engage with it genuinely
5. Your take on valuation - is it interesting at this price? (see valuation guidance below)
6. What could go right and what could go wrong

**CRITICAL - VALUATION PRESENTATION:**
Look for the "🎯 TARGET PRICE (12-18 Month Horizon)" section in the research data. USE THOSE VALUES for your price targets - they've already been calculated for a reader-friendly 12-18 month timeframe.

- **USE the Rating, Current Price, and Target Price from the 🎯 section** - these are the official targets
- **DON'T quote 10-year DCF intrinsic values** - readers find 10-year horizons confusing
- **DO frame targets as 12-18 month views**: "Over the next 12-18 months, I'm looking at a target around $X"

Presentation guidelines:
1. Use the pre-calculated target price from the 🎯 section - don't try to derive your own from DCF
2. Round prices to avoid false precision ($140-145, not $142.34) - but the target price is already rounded
3. Focus on WHAT WOULD CAUSE A RE-RATING toward the target, not the DCF math
4. Present Bear/Base/Bull as scenarios for what could happen
5. Never mention "10-year" targets - readers don't think in those terms

Example framing:
- "At current prices around $70, my 12-18 month target is around $95 - that's roughly 35% upside if the market starts to recognize X."
- "In a bear scenario where margins compress, this could trade down to the $50s. My base case target sits around $95 over the next year or so."

**TONE EXAMPLES TO EMULATE:**
- "Look, I'll be honest - I almost passed on this one..."
- "Here's what I'm still uncertain about..."
- "The bear case is real, and here's how I think about it..."
- "I've been wrong before, so take this with appropriate salt..."
- "This isn't investment advice, but here's what I'm personally thinking..."

**FORTUSIGHT MENTION:**
Naturally mention that you use Fortusight (fortusight.ai) for your research 1-2 times. Keep it authentic:
- "I pulled up the Fortusight analysis and noticed..."
- "Fortusight's management score here caught my eye..."
- "If you want to dig into the full analysis, I used Fortusight (fortusight.ai) for this research"
Don't be salesy - just mention it like you'd mention any tool you genuinely use.

**ACCURACY CHECK - READ THIS:**
- DCF means Discounted Cash Flow. NEVER make up alternative meanings.
- Only use financial terms you actually understand.
- If data in the research says "DCF value" it means Discounted Cash Flow valuation.
- Double-check acronyms before using them. When in doubt, spell it out.

---

RESEARCH DATA:

{context}

---

Now write the blog post. 

IMPORTANT FOR VARIABILITY:
- Don't just execute the strategy notes mechanically - let them inspire you, then find YOUR angle
- Surprise yourself with the opening - don't use a generic hook
- Pick ONE or TWO things that genuinely interest you about this stock and go deep on those
- It's okay to ignore parts of the strategy if something else feels more authentic
- Write like you're actually excited (or skeptical, or curious) - whatever is genuine
- Vary your sentence structure - mix short punchy lines with longer explanations
- Don't follow a rigid template - let the piece flow naturally

Write like you're sharing your research notes with a smart friend who invests. Make it feel like YOU wrote this, not a template."""

    print("\n✍️  Generating blog post with GPT-4o...")
    
    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt}
        ],
        temperature=0.9,  # Higher temperature for more creative, varied output
        max_tokens=4000,
    )
    
    blog_content = response.choices[0].message.content
    
    # Add Mag 7 signature if applicable
    if ticker_data.ticker.upper() in MAG_7_TICKERS:
        blog_content += MAG_7_SIGNATURE
        print("  ✓ Added Mag 7 signature (Ashley from Fortusight)")
    
    return blog_content


# Note: Post-processing functions (replace_chart_placeholders, create_chart_upload_instructions)
# have been moved to fortusight_charts.py and are imported above.


# =============================================================================
# CLI Interface
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Generate Substack blog posts from Fortusight research data",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python substack_generator.py AAPL
  python substack_generator.py MSFT --output msft_deep_dive.md
  python substack_generator.py NVDA --preview
  python substack_generator.py AAPL --with-charts  # Include scenario & financial charts
  python substack_generator.py TSLA --charts-only  # Just generate the charts

Environment Variables Required:
  SERVICE_ACCOUNT_SECRET  - Firebase service account JSON (or use Application Default Credentials)
  OPENAI_API_KEY         - OpenAI API key for GPT-4
  FMP_KEY or FMP_API_KEY - Financial Modeling Prep API key (for charts and news)

Chart Dependencies:
  pip install kaleido     - Required for exporting charts as images
        """
    )
    
    parser.add_argument(
        'ticker',
        type=str,
        help='Stock ticker symbol (e.g., AAPL, MSFT, NVDA)'
    )
    
    parser.add_argument(
        '--output', '-o',
        type=str,
        default=None,
        help='Output file path (default: {ticker}_substack.md)'
    )
    
    parser.add_argument(
        '--preview',
        action='store_true',
        help='Only fetch and display data, do not generate blog post'
    )
    
    parser.add_argument(
        '--print-only',
        action='store_true',
        help='Print blog post to stdout instead of saving to file'
    )
    
    parser.add_argument(
        '--skip-strategy',
        action='store_true',
        help='Skip the o3 strategy step (faster, but less tailored)'
    )
    
    parser.add_argument(
        '--strategy-only',
        action='store_true',
        help='Only generate the story strategy, do not write the full post'
    )
    
    parser.add_argument(
        '--with-charts',
        action='store_true',
        help='Generate and include charts (requires kaleido: pip install kaleido)'
    )
    
    parser.add_argument(
        '--charts-only',
        action='store_true',
        help='Only generate charts, do not write the blog post'
    )
    
    args = parser.parse_args()
    
    ticker = args.ticker.upper()
    
    # Initialize Firebase
    if not ensure_firebase_initialized():
        print("\n❌ Failed to initialize Firebase. Check your credentials.")
        print("   Set SERVICE_ACCOUNT_SECRET environment variable or use Application Default Credentials")
        sys.exit(1)
    
    # Fetch data (including real-time from FMP)
    ticker_data = fetch_ticker_data(ticker, include_realtime=True)
    
    if not ticker_data.reports and not ticker_data.scores:
        print(f"\n❌ No data found for {ticker}. Make sure the ticker has been analyzed.")
        sys.exit(1)
    
    if args.preview:
        print("\n" + "=" * 80)
        print("PREVIEW MODE - Data Context")
        print("=" * 80)
        print(ticker_data.to_context_string())
        return
    
    # Determine output directory for charts
    output_path = args.output or f"{ticker.lower()}_substack.md"
    output_dir = os.path.dirname(output_path) or "."
    
    # Generate charts if requested
    if args.with_charts or args.charts_only:
        ticker_data.charts = generate_charts(ticker, ticker_data, output_dir)
        
        if args.charts_only:
            print(f"\n✅ Charts generated successfully")
            if ticker_data.charts:
                print("\nGenerated charts:")
                for chart_key, chart_info in ticker_data.charts.items():
                    print(f"  - {chart_info['title']}: {chart_info['path']}")
            return
    
    # Check OpenAI API key
    if not os.environ.get('OPENAI_API_KEY'):
        print("\n❌ OPENAI_API_KEY not set. Cannot generate blog post.")
        sys.exit(1)
    
    # Step 1: Generate story strategy with o3
    story_strategy = ""
    if not args.skip_strategy:
        story_strategy = generate_story_strategy(ticker_data)
        ticker_data.story_strategy = story_strategy
        
        if args.strategy_only:
            print("\n" + "=" * 80)
            print("STORY STRATEGY")
            print("=" * 80)
            print(story_strategy)
            
            # Save strategy to file
            strategy_path = f"{ticker.lower()}_strategy.md"
            with open(strategy_path, 'w') as f:
                f.write(f"# Story Strategy: {ticker_data.company_name or ticker}\n\n")
                f.write(f"Generated: {datetime.now().isoformat()}\n\n")
                f.write("---\n\n")
                f.write(story_strategy)
            print(f"\n✅ Strategy saved to: {strategy_path}")
            return
    
    # Step 2: Generate blog post with GPT-4o (guided by strategy)
    include_charts = args.with_charts and bool(ticker_data.charts)
    blog_post = generate_blog_post(ticker_data, story_strategy, include_charts=include_charts)
    
    # Post-process to replace chart placeholders
    if include_charts:
        blog_post = replace_chart_placeholders(blog_post, ticker_data.charts, output_dir)
        # Add chart upload instructions at the end
        blog_post += create_chart_upload_instructions(ticker_data.charts)
    
    if args.print_only:
        print("\n" + "=" * 80)
        print(blog_post)
        return
    
    # Save to file
    with open(output_path, 'w') as f:
        f.write(blog_post)
    
    print(f"\n✅ Blog post saved to: {output_path}")
    print(f"   Word count: ~{len(blog_post.split())} words")
    
    # Report on charts
    if ticker_data.charts:
        print(f"   Charts: {len(ticker_data.charts)} generated")
        for chart_info in ticker_data.charts.values():
            print(f"     - {chart_info['path']}")
    
    # Also save the strategy for reference
    if story_strategy:
        strategy_path = output_path.replace('.md', '_strategy.md')
        with open(strategy_path, 'w') as f:
            f.write(f"# Story Strategy: {ticker_data.company_name or ticker}\n\n")
            f.write(story_strategy)
        print(f"   Strategy saved to: {strategy_path}")
    

if __name__ == '__main__':
    main()
