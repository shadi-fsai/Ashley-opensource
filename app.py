"""
Ashley - Substack Blog Post Generator by Fortusight
====================================================

https://fortusight.ai | https://fortusight.ai/app

A beautiful interface for generating compelling Substack blog posts
from Fortusight's institutional-quality stock research.

Fortusight provides:
- Moat Analysis - Competitive advantages like Buffett looks for
- Management Scoring - Leadership quality and capital allocation  
- DCF Valuation - Bear/base/bull scenarios with clear targets
- Risk Assessment - Red flags before they hurt you

FREE for Magnificent 7: AAPL, MSFT, GOOGL, AMZN, META, NVDA, TSLA
Start free: https://fortusight.ai/app

Run with: streamlit run app.py
"""

import base64
import json
import os
import re
from datetime import datetime

import streamlit as st

# Import from our generator module
from substack_generator import (
    ensure_firebase_initialized,
    fetch_ticker_data,
    generate_blog_post,
    generate_story_strategy,
    download_from_firebase,
    determine_timing_context,
    generate_charts,
    replace_chart_placeholders,
    AVAILABLE_CHARTS,
)
import zipfile
from io import BytesIO

# =============================================================================
# Page Configuration
# =============================================================================

st.set_page_config(
    page_title="Substack Generator | Fortusight",
    page_icon="📝",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS for a clean, professional look
st.markdown("""
<style>
    .main > div {
        padding-top: 2rem;
    }
    .stButton > button {
        width: 100%;
        background-color: #FF6719;
        color: white;
        border: none;
        padding: 0.75rem 1.5rem;
        font-size: 1.1rem;
        font-weight: 600;
        border-radius: 8px;
    }
    .stButton > button:hover {
        background-color: #E55A14;
    }
    .metric-card {
        background-color: #f8f9fa;
        border-radius: 8px;
        padding: 1rem;
        text-align: center;
    }
    .blog-preview {
        background-color: #fafafa;
        border: 1px solid #e0e0e0;
        border-radius: 8px;
        padding: 2rem;
        font-family: 'Georgia', serif;
        line-height: 1.8;
    }
    h1 {
        color: #1a1a1a;
    }
    .sidebar-info {
        background-color: #f0f2f6;
        border-radius: 8px;
        padding: 1rem;
        margin-bottom: 1rem;
    }
</style>
""", unsafe_allow_html=True)


# =============================================================================
# Sidebar
# =============================================================================

with st.sidebar:
    st.image("https://substack.com/img/substack.svg", width=150)
    st.title("Blog Generator")
    
    st.markdown("---")
    
    # Environment check
    st.markdown("### 🔐 Configuration")
    
    firebase_ok = bool(os.environ.get('SERVICE_ACCOUNT_SECRET'))
    openai_ok = bool(os.environ.get('OPENAI_API_KEY'))
    fmp_ok = bool(os.environ.get('FMP_API_KEY'))
    
    if firebase_ok:
        st.success("✓ Firebase configured")
    else:
        st.warning("⚠️ Set SERVICE_ACCOUNT_SECRET")
        
    if openai_ok:
        st.success("✓ OpenAI configured (o3 + GPT-4o)")
    else:
        st.warning("⚠️ Set OPENAI_API_KEY")
    
    if fmp_ok:
        st.success("✓ FMP configured (news + earnings)")
    else:
        st.info("ℹ️ Set FMP_API_KEY for news/earnings")
    
    # Check for kaleido (chart export)
    try:
        import kaleido
        kaleido_ok = True
    except ImportError:
        kaleido_ok = False
    
    if kaleido_ok:
        st.success("✓ Kaleido installed (charts)")
    else:
        st.info("ℹ️ pip install kaleido for charts")
    
    st.markdown("---")
    
    # Chart settings
    st.markdown("### 📊 Chart Options")
    include_charts = st.checkbox(
        "Intelligent Chart Selection",
        value=True,
        help="o3 analyzes the data and selects 2-4 charts that best support the story"
    )
    
    if include_charts:
        st.caption("o3 will analyze and select from:")
        st.markdown("""
        - 📈 Scenario/Valuation charts
        - 📊 Growth & profitability  
        - 💰 Balance sheet strength
        - 📉 Operational efficiency
        - 💵 Dividend sustainability
        """)
        st.caption("*Charts are chosen based on the story angle*")
    
    st.markdown("---")
    
    st.markdown("### 📚 About")
    st.markdown("""
    This tool transforms [Fortusight's](https://fortusight.ai/app) 
    institutional-quality stock research into compelling 
    Substack articles that sophisticated retail investors 
    will want to share.
    
    **Three-Step Process:**
    1. **Charts**: Generate beautiful visualizations
    2. **o3 Strategy**: Find the unique angle
    3. **GPT-4o Writing**: Polish into an article
    
    **Fortusight Research Includes:**
    - 🏰 Moat Analysis
    - 👔 Management Scoring
    - 💰 DCF Valuation
    - ⚠️ Risk Assessment
    - 📈 Catalyst Tracking
    """)
    
    st.markdown("---")
    
    st.markdown("### 🚀 Try Fortusight Free")
    st.markdown("""
    **Mag 7 stocks are FREE forever:**
    
    AAPL, MSFT, GOOGL, AMZN, META, NVDA, TSLA
    
    [**Start analyzing →**](https://fortusight.ai/app)
    """)
    
    st.markdown("---")
    st.caption("Built by [Fortusight](https://fortusight.ai) • 2026")


# =============================================================================
# Helper Functions
# =============================================================================

def _get_chart_description(chart_key: str) -> str:
    """Get description for a chart type."""
    if chart_key in AVAILABLE_CHARTS:
        return AVAILABLE_CHARTS[chart_key].get('description', '')
    return ""


def create_download_zip(blog_post: str, charts: dict, ticker: str) -> BytesIO:
    """Create a ZIP file containing the blog post and chart images."""
    zip_buffer = BytesIO()
    
    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
        # Add the blog post
        filename = f"{ticker.lower()}_substack_{datetime.now().strftime('%Y%m%d')}.md"
        zip_file.writestr(filename, blog_post)
        
        # Add chart images
        for chart_key, chart_info in charts.items():
            if 'figure' in chart_info:
                try:
                    # Export chart to PNG bytes
                    img_bytes = chart_info['figure'].to_image(format="png", scale=2)
                    zip_file.writestr(f"charts/{chart_key}.png", img_bytes)
                except Exception as e:
                    pass  # Skip if kaleido not available
    
    zip_buffer.seek(0)
    return zip_buffer


# =============================================================================
# Main Content
# =============================================================================

st.title("📝 Substack Blog Post Generator")
st.markdown("*Transform research into compelling investment narratives*")

# Ticker input
col1, col2 = st.columns([3, 1])

with col1:
    ticker = st.text_input(
        "Enter Stock Ticker",
        placeholder="e.g., AAPL, MSFT, NVDA",
        help="Enter the ticker symbol for the company you want to write about"
    ).upper().strip()

with col2:
    st.markdown("<br>", unsafe_allow_html=True)
    generate_button = st.button("🚀 Generate Post", type="primary", disabled=not ticker)


# =============================================================================
# Data Fetching & Generation
# =============================================================================

if ticker and generate_button:
    
    # Initialize Firebase
    with st.spinner("Connecting to database..."):
        if not ensure_firebase_initialized():
            st.error("❌ Failed to connect to Firebase. Check your credentials.")
            st.stop()
    
    # Fetch data
    with st.spinner(f"Fetching research data for {ticker}..."):
        ticker_data = fetch_ticker_data(ticker)
    
    if not ticker_data.reports and not ticker_data.scores:
        st.error(f"❌ No research data found for {ticker}. Make sure this ticker has been analyzed in Fortusight.")
        st.stop()
    
    # Show what we found
    st.markdown("---")
    st.markdown("### 📊 Research Data Retrieved")
    
    col1, col2, col3, col4, col5 = st.columns(5)
    
    with col1:
        st.metric("Company", ticker_data.company_name or ticker)
    with col2:
        st.metric("Reports", len(ticker_data.reports))
    with col3:
        st.metric("Scores", len(ticker_data.scores))
    with col4:
        st.metric("News", len(ticker_data.news))
    with col5:
        has_earnings = "✓" if ticker_data.earnings_calendar else "✗"
        st.metric("Earnings Cal.", has_earnings)
    
    # Show timing context
    if ticker_data.earnings_calendar:
        timing_context = determine_timing_context(ticker_data.earnings_calendar)
        st.info(f"📅 **Timing Context:** {timing_context.split(chr(10))[0]}")
    
    # Show available data in expander
    with st.expander("📋 View available data sources"):
        if ticker_data.reports:
            st.markdown("**Reports:**")
            st.write(", ".join(ticker_data.reports.keys()))
        if ticker_data.scores:
            st.markdown("**Scores:**")
            st.write(", ".join(ticker_data.scores.keys()))
        if ticker_data.valuation:
            st.markdown("**Valuation:**")
            st.write(", ".join(ticker_data.valuation.keys()))
        if ticker_data.news:
            st.markdown("**Recent News Headlines:**")
            for article in ticker_data.news[:5]:
                st.write(f"• {article.get('title', 'No title')[:80]}...")
    
    # Step 1: Generate story strategy with o3
    st.markdown("---")
    st.markdown("### 🧠 Step 1: Story Strategy (o3)")
    
    with st.spinner("Analyzing timing, news, and research to find the unique angle..."):
        try:
            story_strategy = generate_story_strategy(ticker_data)
            ticker_data.story_strategy = story_strategy
        except Exception as e:
            st.error(f"❌ Error generating strategy: {e}")
            story_strategy = ""
    
    if story_strategy:
        with st.expander("📝 View Story Strategy", expanded=True):
            st.markdown(story_strategy)
    
    # Step 2: Generate Charts with o3 Selection (if enabled)
    charts_generated = {}
    chart_figures = {}
    
    if include_charts:
        st.markdown("---")
        st.markdown("### 📊 Step 2: Intelligent Chart Selection (o3)")
        st.caption("Analyzing financial data and selecting charts that best support the narrative...")
        
        with st.spinner("o3 analyzing which charts support the story..."):
            try:
                # Use the new intelligent chart generation
                from substack_generator import generate_charts
                
                charts_generated = generate_charts(
                    ticker, 
                    ticker_data, 
                    output_dir=".",
                    story_strategy=story_strategy,
                    use_o3_selection=True
                )
                
                ticker_data.charts = charts_generated
                
                if charts_generated:
                    st.success(f"✓ Selected and generated {len(charts_generated)} charts")
                    
                    # Show what was selected and why with placement info
                    for chart_key, chart_info in charts_generated.items():
                        reason = chart_info.get('reason', '')
                        section = chart_info.get('placement_section', '')
                        instruction = chart_info.get('placement_instruction', '')
                        
                        with st.container():
                            st.markdown(f"**📊 {chart_info['title']}**")
                            if reason:
                                st.markdown(f"*Why:* {reason}")
                            if section:
                                st.markdown(f"*Section:* {section}")
                            if instruction:
                                st.caption(f"📍 {instruction[:100]}...")
                    
                    # Extract figures for display
                    chart_figures = {k: v['figure'] for k, v in charts_generated.items() if 'figure' in v}
                
            except Exception as e:
                st.warning(f"⚠️ Chart generation encountered an issue: {e}")
                import traceback
                st.code(traceback.format_exc())
        
        # Display charts in expanders
        if chart_figures:
            with st.expander("📈 Preview Selected Charts", expanded=True):
                for chart_key, fig in chart_figures.items():
                    try:
                        img_bytes = fig.to_image(format="png", scale=2)
                        st.image(img_bytes, caption=chart_key, use_container_width=True)
                    except Exception:
                        st.plotly_chart(fig, use_container_width=True, key=f"preview_{chart_key}")
    
    # Step 3: Generate blog post with GPT-4o
    st.markdown("---")
    step_num = "3" if include_charts else "2"
    st.markdown(f"### ✍️ Step {step_num}: Writing Blog Post (GPT-4o)")
    
    with st.spinner("Writing the blog post based on strategy... This may take 30-60 seconds."):
        try:
            blog_post = generate_blog_post(ticker_data, story_strategy, include_charts=bool(charts_generated))
        except Exception as e:
            st.error(f"❌ Error generating blog post: {e}")
            st.stop()
    
    st.success("✅ Blog post generated successfully!")
    
    # Display the blog post
    st.markdown("---")
    st.markdown("### 📄 Your Substack Blog Post")
    
    # Stats
    word_count = len(blog_post.split())
    read_time = max(1, word_count // 200)
    
    if charts_generated:
        col1, col2 = st.columns(2)
        with col1:
            st.metric("Reading Time", f"~{read_time} min")
        with col2:
            st.metric("Charts", len(charts_generated))
    else:
        st.metric("Reading Time", f"~{read_time} min")
    
    # Display the blog post - simple preview with charts inline
    if charts_generated:
        # Pre-convert charts to images once
        chart_images = {}
        for chart_key, chart_info in charts_generated.items():
            if 'figure' in chart_info:
                try:
                    chart_images[chart_key] = chart_info['figure'].to_image(format="png", scale=2)
                except Exception:
                    pass
        
        st.markdown("### 📖 Preview")
        st.caption("Right-click any chart → Copy Image → Paste into Substack")
        st.markdown("---")
        
        # Split blog post by chart placeholders and render inline
        parts = re.split(r'\[CHART:\s*(\w+)\]', blog_post)
        
        for i, part in enumerate(parts):
            if i % 2 == 0:
                # Text content - render as markdown
                if part.strip():
                    escaped_part = part.replace('$', '&#36;')
                    st.markdown(f'<div class="blog-preview">{escaped_part}</div>', unsafe_allow_html=True)
            else:
                # Chart - render inline
                chart_key = part.strip()
                if chart_key in chart_images:
                    chart_title = charts_generated.get(chart_key, {}).get('title', chart_key)
                    st.image(chart_images[chart_key], caption=chart_title, use_container_width=True)
                elif chart_key in charts_generated and 'figure' in charts_generated[chart_key]:
                    st.plotly_chart(charts_generated[chart_key]['figure'], use_container_width=True, key=f"inline_{chart_key}")
        
        st.markdown("---")
        
        # Raw markdown in expander
        with st.expander("📝 Raw Markdown"):
            st.code(blog_post, language="markdown")
    else:
        # No charts - simple preview
        escaped_blog_post = blog_post.replace('$', '&#36;')
        st.markdown(f'<div class="blog-preview">{escaped_blog_post}</div>', unsafe_allow_html=True)
        
        with st.expander("📝 Raw Markdown"):
            st.code(blog_post, language="markdown")


# =============================================================================
# Empty State
# =============================================================================

if not ticker:
    st.markdown("---")
    
    # Quick examples
    st.markdown("### 🎯 Quick Start")
    st.markdown("Enter a ticker above or try one of these examples:")
    
    example_cols = st.columns(5)
    examples = ["AAPL", "MSFT", "NVDA", "GOOGL", "META"]
    
    for col, example in zip(example_cols, examples):
        with col:
            if st.button(example, key=f"example_{example}"):
                st.session_state['ticker'] = example
                st.rerun()
    
    st.markdown("---")
    
    # Feature highlights
    st.markdown("### ✨ What You'll Get")
    
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        st.markdown("""
        #### 📈 Data-Driven Analysis
        Every claim backed by specific 
        numbers and metrics from comprehensive 
        research reports.
        """)
    
    with col2:
        st.markdown("""
        #### 📊 Beautiful Charts
        Professional visualizations including
        scenario analysis, financials, and
        EPS projections.
        """)
    
    with col3:
        st.markdown("""
        #### 🎯 Contrarian Insights
        Highlights what the market might 
        be missing—not just consensus 
        Wall Street views.
        """)
    
    with col4:
        st.markdown("""
        #### 📤 Share-Worthy Content
        Written to be forwarded—the kind 
        of analysis that builds your 
        reputation.
        """)
