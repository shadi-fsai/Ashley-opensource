# Ashley - AI-Powered Substack Blog Generator

<p align="center">
  <img src="./assets/Ashley.jpg" alt="Ashley - Fortusight's AI Blog Generator" width="400">
</p>

> **Built by [Fortusight](https://fortusight.ai)** - AI-powered stock research for individual investors

Transform stock research data into compelling, shareable Substack blog posts using OpenAI's o3 and GPT-4o models.

---

## 🚀 Try Fortusight Free

**This tool works best with [Fortusight](https://fortusight.ai/app) research data.**

Fortusight provides institutional-quality stock analysis that individual investors can actually use:

- **Moat Analysis** - Understand competitive advantages like Buffett does
- **Management Scoring** - Evaluate leadership quality and capital allocation
- **DCF Valuation** - See bear/base/bull scenarios with clear price targets
- **Risk Assessment** - Identify red flags before they hurt you
- **Catalyst Tracking** - Know what could move the stock

**The Magnificent 7 stocks are FREE forever:**
- Apple (AAPL), Microsoft (MSFT), Google (GOOGL), Amazon (AMZN)
- Meta (META), Nvidia (NVDA), Tesla (TSLA)

👉 **[Start analyzing for free at fortusight.ai/app](https://fortusight.ai/app)**

---

## What Ashley Does

Ashley is a two-step AI content generation system that:

1. **Strategy Phase (o3)**: Analyzes earnings calendar, recent news, and Fortusight research to find the unique storyline angle for a specific stock at this specific moment
2. **Writing Phase (GPT-4o)**: Executes the strategy to write a polished, compelling blog post with professional charts

The result is investment content that sophisticated retail investors would actually want to share with their friends.

## Features

- **Two-Step AI Process**: o3 for strategic thinking, GPT-4o for polished writing
- **Fortusight Integration**: Pulls comprehensive research from Fortusight's database
- **Intelligent Chart Selection**: AI selects 2-4 charts from 13 available types that best support the narrative
- **Real-Time Context**: Fetches recent news and earnings calendar to position articles correctly
- **Timing-Aware Narratives**: Automatically frames articles based on earnings timing (preview, reaction, or mid-quarter)
- **Beautiful Streamlit UI**: Interactive interface for generating and previewing posts
- **CLI Support**: Command-line interface for scripting and automation

## Quick Start

### Prerequisites

- Python 3.13+
- [uv](https://docs.astral.sh/uv/) (recommended) or pip
- OpenAI API key with access to o3 and GPT-4o
- **Fortusight account** - [Sign up free](https://fortusight.ai/app) to get research data
- FMP API key (optional, for news and earnings data)

### Installation

```bash
# Clone the repository
git clone https://github.com/fortusight/ashley.git
cd ashley

# Install dependencies with uv (recommended)
uv sync

# Or with pip
pip install -e .
```

### Configuration

```bash
# Copy the example environment file
cp .env.example .env

# Edit .env with your credentials
```

Required environment variables:

| Variable | Description | Required |
|----------|-------------|----------|
| `SERVICE_ACCOUNT_SECRET` | Firebase service account JSON (for Fortusight data access) | Yes |
| `OPENAI_API_KEY` | OpenAI API key for o3 and GPT-4o | Yes |
| `FMP_API_KEY` | Financial Modeling Prep API key for news & earnings | Recommended |

### Running

**Option 1: Streamlit UI (Recommended)**

```bash
uv run streamlit run app.py
# or
streamlit run app.py
```

Then open http://localhost:8501 in your browser.

**Option 2: Command Line**

```bash
# Generate a blog post
python substack_generator.py AAPL

# Specify output file
python substack_generator.py MSFT --output msft_deep_dive.md

# Preview data without generating
python substack_generator.py NVDA --preview

# Only generate the story strategy
python substack_generator.py GOOGL --strategy-only

# Skip strategy step (faster, less tailored)
python substack_generator.py META --skip-strategy

# Print to stdout
python substack_generator.py AMZN --print-only

# Include charts
python substack_generator.py AAPL --with-charts
```

## How It Works with Fortusight

Ashley is designed to work with [Fortusight's](https://fortusight.ai) comprehensive research database. When you analyze a stock on Fortusight, the platform generates:

### Research Reports
- **Company Profile** - Business model, revenue breakdown, key metrics
- **Industry Analysis** - Market size, growth trends, competitive dynamics
- **Competition Analysis** - Peer comparison, market positioning
- **Management Analysis** - Leadership quality, track record, incentives
- **Capital Allocation** - How management deploys capital
- **Moat Report** - Competitive advantages and durability

### Quantitative Scores
- **Moat Score** - Competitive advantage strength (0-100)
- **Financial Score** - Balance sheet and profitability health
- **Management Score** - Leadership quality assessment
- **Catalyst Score** - Near-term catalyst potential

### Valuation
- **DCF Model** - Discounted cash flow with multiple scenarios
- **Bear/Base/Bull Cases** - Clear price targets for each scenario
- **Expected Return** - Probability-weighted expected returns

Ashley pulls all of this data and uses AI to craft a compelling narrative that a sophisticated investor would want to read and share.

**Don't have Fortusight data?** [Sign up for free](https://fortusight.ai/app) to start analyzing stocks. The Magnificent 7 (AAPL, MSFT, GOOGL, AMZN, META, NVDA, TSLA) are free forever!

## Available Charts

Ashley can generate 13 types of professional charts based on Fortusight's financial data:

| Chart | Category | Best For |
|-------|----------|----------|
| `scenario_comparison` | Valuation | Comparing investment returns across scenarios |
| `eps_projections` | Valuation | Forward earnings growth |
| `historical_price` | Price | Long-term price trajectory |
| `historical_financials` | Growth | Revenue, income, EPS trends |
| `performance_metrics` | Profitability | Margins and ROIC |
| `shares_outstanding` | Capital | Buybacks vs dilution |
| `debt_vs_fcf` | Financial Health | Debt serviceability |
| `cash_vs_debt` | Financial Health | Balance sheet strength |
| `retained_earnings` | Capital | Long-term value creation |
| `receivables_vs_revenue` | Operational | Collection efficiency |
| `inventory_vs_revenue` | Operational | Inventory management |
| `goodwill_vs_assets` | Asset Quality | M&A integration risk |
| `dividend_sustainability` | Dividends | Payout coverage |

The o3 model analyzes the story strategy and Fortusight's financial data to automatically select 2-4 charts that best support the narrative.

## Output Voice & Style

Generated posts are written in an **investor-to-investor** style - the same voice used throughout Fortusight's research:

- **Conversational**: Like sharing research notes with a smart friend
- **Transparent**: Shows reasoning AND uncertainties
- **Helpful**: Explains frameworks and thinking, not just conclusions
- **Grounded Confidence**: Rooted in doing the work, not ego
- **Honest**: Engages genuinely with the bear case

**Example voice:**
> "Look, I'll be honest - I almost passed on this one. The headline numbers aren't sexy. But then I pulled up the Fortusight analysis and started looking at their customer retention..."

> "I've been wrong before, so take this with appropriate salt, but here's why I think the market is mispricing this..."

## Project Structure

```
ashley/
├── app.py                  # Streamlit web interface
├── substack_generator.py   # Core generation logic (Fortusight integration)
├── pyproject.toml          # Project dependencies
├── .env.example            # Environment template
├── .gitignore              # Git ignore rules
├── LICENSE                 # MIT License
└── README.md               # This file
```

## API Costs

Approximate costs per article:

- **o3 (Strategy)**: ~$0.10-0.30 depending on Fortusight research data size
- **GPT-4o (Writing)**: ~$0.05-0.15 depending on output length
- **FMP API**: Free tier available (250 calls/day)
- **Fortusight**: Free for Mag 7 stocks, subscription for full access

## Troubleshooting

### Firebase Connection Issues

```
❌ Failed to initialize Firebase
```

This connects to Fortusight's database. Make sure `SERVICE_ACCOUNT_SECRET` contains valid JSON on a single line. Contact Fortusight support if you need access credentials.

### Missing Charts

```
⚠️ Chart generation encountered an issue
```

Install kaleido for chart export:

```bash
pip install kaleido
```

### No News/Earnings Data

```
⚠️ FMP_API_KEY not set
```

Get a free API key from [Financial Modeling Prep](https://financialmodelingprep.com/developer/docs/).

### No Research Data

```
❌ No research data found for TICKER
```

The ticker hasn't been analyzed in Fortusight yet. [Run an analysis](https://fortusight.ai/app) first, then try again.

---

## About Fortusight

**[Fortusight](https://fortusight.ai)** is an AI-powered stock research platform that gives individual investors access to institutional-quality analysis.

We believe everyone deserves the same quality of research that hedge funds get. Our AI analyzes companies the way Warren Buffett and Charlie Munger taught us:

- 📊 **Deep Fundamental Analysis** - Not just numbers, but understanding the business
- 🏰 **Moat Assessment** - Identify durable competitive advantages
- 👔 **Management Evaluation** - Track record, incentives, capital allocation
- 💰 **Valuation Scenarios** - Bear, base, and bull cases with clear targets
- ⚠️ **Risk Identification** - Know what could go wrong before it does

### Free Access

**The Magnificent 7 are free forever:**
- Apple (AAPL), Microsoft (MSFT), Google (GOOGL), Amazon (AMZN)
- Meta (META), Nvidia (NVDA), Tesla (TSLA)

👉 **[Start your free research at fortusight.ai/app](https://fortusight.ai/app)**

### For Developers

Ashley is open-source under the MIT license. We encourage you to:
- Use it to generate content from Fortusight research
- Modify it for your own workflows
- Contribute improvements back to the project
- Build on top of Fortusight's research platform

**Questions? Feedback? Want API access?**
- Website: [fortusight.ai](https://fortusight.ai)
- App: [fortusight.ai/app](https://fortusight.ai/app)
- Twitter: [@fortusight](https://twitter.com/fortusight)

---

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## License

MIT License - see LICENSE file for details.

---

**Built with ❤️ by [Fortusight](https://fortusight.ai)** - Making institutional-quality research accessible to everyone.
