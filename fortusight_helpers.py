"""
Fortusight Helper Functions
============================

https://fortusight.ai | https://fortusight.ai/app

Utility functions for processing Fortusight research data, including
price target calculations and financial formatting.

Fortusight provides institutional-quality stock analysis:
- Moat Analysis - Competitive advantages like Buffett looks for
- Management Scoring - Leadership quality and capital allocation
- DCF Valuation - Bear/base/bull scenarios with clear targets
- Risk Assessment - Red flags before they hurt you

FREE for Magnificent 7: AAPL, MSFT, GOOGL, AMZN, META, NVDA, TSLA
Start your free research at: https://fortusight.ai/app
"""


# =============================================================================
# Price Target Helpers (12-18 month horizon for readers)
# =============================================================================
# These functions convert Fortusight's DCF analysis into reader-friendly
# price targets that individual investors can actually use.
# =============================================================================

def round_price_no_false_precision(price: float) -> float:
    """
    Round price to avoid false precision based on magnitude, using $5 increments at scale.
    
    Fortusight's DCF model produces precise values, but we round them to avoid
    implying false precision in our price targets.
    """
    if price >= 1000:
        return round(price / 50) * 50  # Round to nearest 50 (1300, 1250, 1200)
    elif price >= 100:
        return round(price / 5) * 5  # Round to nearest 5 (130, 125, 120)
    elif price >= 10:
        return round(price * 2) / 2  # Round to nearest 0.5 (13, 12.5, 12)
    else:
        return round(price, 1)  # Round to 1 decimal for low-priced stocks


def calculate_target_price_info(analysis_data: dict) -> dict:
    """
    Calculate 12-18 month target prices based on Fortusight's analyzed results.
    
    Converts Fortusight's expected return calculations into actionable price
    targets that readers can use to evaluate investment opportunities.
    
    Args:
        analysis_data: The analyzed_results dict fetched from Fortusight's database
        
    Returns:
        dict with recommendation, current price, and target price info
        
    Example:
        >>> data = {'buy_signal': True, 'expected_return': 0.25, 'price_at_analysis': 100}
        >>> result = calculate_target_price_info(data)
        >>> result['recommendation']
        'BUY'
        >>> result['target_price_str']
        '$130'
    """
    if not analysis_data:
        return {}
    
    buy_signal = analysis_data.get('buy_signal', False)
    sell_signal = analysis_data.get('sell_signal', False)
    expected_return = analysis_data.get('expected_return', 0)
    current_price = analysis_data.get('price_at_analysis', 0)
    
    if not current_price or not expected_return:
        return {}
    
    # Determine recommendation based on Fortusight's signals
    if buy_signal:
        recommendation = "BUY"
    elif sell_signal:
        recommendation = "SHORT"
    else:
        recommendation = "HOLD"
    
    # Calculate 12-18 month target price range
    target_12m = current_price * (1 + expected_return)
    target_18m = current_price * (1 + expected_return) ** 1.5
    target_avg = (target_12m + target_18m) / 2
    target_price_rounded = round_price_no_false_precision(target_avg)
    
    # Format target price as integer if whole number
    target_price_str = f"${int(target_price_rounded)}" if target_price_rounded == int(target_price_rounded) else f"${target_price_rounded}"
    
    return {
        'recommendation': recommendation,
        'current_price': current_price,
        'target_price_12_18_months': target_price_rounded,
        'target_price_str': target_price_str,
        'expected_annual_return': expected_return,
        'buy_signal': buy_signal,
        'sell_signal': sell_signal,
    }
