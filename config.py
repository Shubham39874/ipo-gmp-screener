"""
Configuration settings for the Mainboard IPO GMP Screener.
"""

# Web Scraping Configuration
SOURCE_URL = "https://www.investorgain.com/report/ipo-gmp-live/331/ipo/"
REQUEST_TIMEOUT = 30  # Increased for Selenium browser loading
MAX_RETRIES = 3

# Application Defaults
GMP_THRESHOLD_DEFAULT = 15.0
