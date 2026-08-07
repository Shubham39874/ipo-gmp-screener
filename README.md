# Mainboard IPO GMP Screener

A modular Python and Streamlit application designed to pull live Grey Market Premium (GMP) data for Mainboard IPOs. It uses Selenium to execute Javascript and bypass aggressive Cloudflare anti-bot systems.

## Requirements
- Python 3.11+
- Streamlit
- Pandas
- BeautifulSoup4
- Selenium
- Webdriver Manager
- **Note:** You must have Google Chrome installed on your machine for Selenium to run properly.

## How to Install & Run

1. **Clone / Create the Directory**
   Make sure all files (`app.py`, `scraper.py`, `config.py`, etc.) are placed in the same project folder.

2. **Create a Virtual Environment (Recommended)**
   ```bash
   python -m venv venv
   source venv/bin/activate  # Windows: venv\Scripts\activate