# """
# Web scraping and data processing module using Selenium.
# Handles fetching HTML (bypassing Cloudflare JS challenges), parsing the IPO table, cleaning strings, and filtering.
# """
# import re
# import time
# from typing import List, Dict, Any, Tuple
# from bs4 import BeautifulSoup
# import pandas as pd

# # Selenium imports
# from selenium import webdriver
# from selenium.webdriver.chrome.service import Service
# from selenium.webdriver.chrome.options import Options
# from webdriver_manager.chrome import ChromeDriverManager
# from webdriver_manager.core.os_manager import ChromeType

# from config import SOURCE_URL, REQUEST_TIMEOUT, MAX_RETRIES

# def fetch_html() -> str:
#     """
#     Fetches the HTML content using a headless Selenium browser to bypass Cloudflare JS challenges.
#     """
#     options = Options()
#     options.binary_location = "/usr/bin/chromium"  # Points Selenium to the correct Chromium binary
#     options.add_argument("--headless")  # Runs browser invisibly
#     options.add_argument("--disable-gpu")
#     options.add_argument("--no-sandbox")
#     options.add_argument("--disable-dev-shm-usage")
#     options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
#     options.add_argument("--disable-blink-features=AutomationControlled") # Hides automation flags
    
#     for attempt in range(MAX_RETRIES):
#         driver = None
#         try:
#             # Initialize Chrome targeting Chromium specifically
#             driver = webdriver.Chrome(
#                 service=Service(ChromeDriverManager(chrome_type=ChromeType.CHROMIUM).install()), 
#                 options=options
#             )
#             driver.set_page_load_timeout(REQUEST_TIMEOUT)
            
#             # Load URL
#             driver.get(SOURCE_URL)
            
#             # Pause to allow Cloudflare's "Just a moment" JS verification to complete
#             time.sleep(6)
            
#             # Extract the raw HTML after the page has fully loaded
#             html = driver.page_source
#             driver.quit()
#             return html
            
#         except Exception as e:
#             if driver:
#                 driver.quit()
#             if attempt == MAX_RETRIES - 1:
#                 raise ConnectionError(f"Selenium failed to bypass protection after {MAX_RETRIES} attempts. Error: {e}")
#             time.sleep(3)
            
#     return ""

# def extract_price(price_str: str) -> float:
#     """
#     Extracts the upper price band or exact price from a string.
#     """
#     if not price_str or price_str.strip() == '' or '--' in price_str:
#         return 0.0
    
#     if '-' in price_str:
#         price_str = price_str.split('-')[-1]
        
#     match = re.search(r'\d+\.?\d*', price_str.replace(',', ''))
#     if match:
#         return float(match.group())
#     return 0.0

# def extract_gmp_data(gmp_str: str, issue_price: float) -> Tuple[float, float]:
#     """
#     Extracts GMP value and GMP percentage.
#     """
#     if not gmp_str or gmp_str.strip() == '' or '--' in gmp_str:
#         return 0.0, 0.0

#     gmp_value = 0.0
#     gmp_pct = 0.0

#     val_match = re.search(r'₹\s*(-?\d+\.?\d*)', gmp_str)
#     if val_match:
#         gmp_value = float(val_match.group(1))
#     else:
#         fallback_match = re.search(r'^-?\d+\.?\d*', gmp_str.replace(',', '').strip())
#         if fallback_match:
#             gmp_value = float(fallback_match.group())

#     pct_match = re.search(r'\(([-+]?\d+\.?\d*)%\)', gmp_str)
#     if pct_match:
#         gmp_pct = float(pct_match.group(1))
#     else:
#         if issue_price > 0:
#             gmp_pct = round((gmp_value / issue_price) * 100, 2)

#     return gmp_value, gmp_pct

# def get_ipo_data() -> pd.DataFrame:
#     """
#     Scrapes the Mainboard IPO GMP table using robust column mapping.
#     """
#     html = fetch_html()
#     soup = BeautifulSoup(html, 'html.parser')
    
#     tables = soup.find_all('table')
#     target_table = None
    
#     # Ultra-robust table identification by flattening all text inside the table
#     for table in tables:
#         table_text = table.get_text(separator=' ').upper()
#         if 'GMP' in table_text and 'PRICE' in table_text and 'NAME' in table_text:
#             target_table = table
#             break
            
#     if not target_table:
#         raise ValueError("Could not locate the IPO GMP table. The website structure may have changed, or the page did not load correctly.")
        
#     headers = target_table.find('thead')
#     if headers:
#         header_cols = [th.text.strip().lower() for th in headers.find_all('th')]
#     else:
#         first_row = target_table.find('tr')
#         header_cols = [th.text.strip().lower() for th in first_row.find_all(['th', 'td'])]

#     col_map = {
#         'ipo': next((i for i, h in enumerate(header_cols) if 'name' in h or 'ipo' in h), 0),
#         'gmp': next((i for i, h in enumerate(header_cols) if 'gmp' in h and 'updated' not in h), 1),
#         'sub': next((i for i, h in enumerate(header_cols) if 'sub' in h), 3),
#         'price': next((i for i, h in enumerate(header_cols) if 'price' in h), 4),
#         'open': next((i for i, h in enumerate(header_cols) if 'open' in h), 7),
#         'close': next((i for i, h in enumerate(header_cols) if 'close' in h), 8),
#         'listing': next((i for i, h in enumerate(header_cols) if 'listing' in h), 10),
#         'updated': next((i for i, h in enumerate(header_cols) if 'updated' in h), 11),
#     }

#     rows = target_table.find('tbody').find_all('tr') if target_table.find('tbody') else target_table.find_all('tr')[1:]
    
#     parsed_data: List[Dict[str, Any]] = []
    
#     for row in rows:
#         cols = row.find_all('td')
#         if len(cols) < 5: 
#             continue
            
#         def get_col_text(idx: int) -> str:
#             return cols[idx].text.strip() if 0 <= idx < len(cols) else "-"

#         raw_name = get_col_text(col_map['ipo'])
#         raw_price = get_col_text(col_map['price'])
#         raw_gmp = get_col_text(col_map['gmp'])
        
#         if ' SME' in raw_name.upper():
#             continue
            
#         clean_name = raw_name.split(' IPO')[0].strip() if ' IPO' in raw_name else raw_name.strip()
#         issue_price = extract_price(raw_price)
#         gmp_value, gmp_pct = extract_gmp_data(raw_gmp, issue_price)
        
#         parsed_data.append({
#             "IPO Name": clean_name,
#             "Issue Price": issue_price,
#             "GMP": gmp_value,
#             "GMP Percentage": gmp_pct,
#             "Subscription": get_col_text(col_map['sub']),
#             "Open Date": get_col_text(col_map['open']),
#             "Close Date": get_col_text(col_map['close']),
#             "Listing Date": get_col_text(col_map['listing']),
#             "Updated On": get_col_text(col_map['updated'])
#         })
            
#     return pd.DataFrame(parsed_data)

# def filter_ipos(df: pd.DataFrame, threshold: float) -> pd.DataFrame:
#     """
#     Filters the DataFrame for IPOs above the threshold and sorts them.
#     """
#     if df.empty:
#         return df
        
#     filtered_df = df[df['GMP Percentage'] > threshold].copy()
#     filtered_df = filtered_df.sort_values(by='GMP Percentage', ascending=False)
    
#     return filtered_df

"""
Web scraping and data processing module using Selenium.
Handles fetching HTML (bypassing Cloudflare JS challenges), parsing the IPO table, cleaning strings, and filtering.
"""
import re
import time
from typing import List, Dict, Any, Tuple
from bs4 import BeautifulSoup
import pandas as pd

# Selenium imports
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager

from config import SOURCE_URL, REQUEST_TIMEOUT, MAX_RETRIES

def fetch_html() -> str:
    """
    Fetches the HTML content using a headless Selenium browser to bypass Cloudflare JS challenges.
    """
    options = Options()
    options.add_argument("--headless")  # Runs browser invisibly
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
    options.add_argument("--disable-blink-features=AutomationControlled") # Hides automation flags
    
    for attempt in range(MAX_RETRIES):
        driver = None
        try:
            # Initialize Chrome
            driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
            driver.set_page_load_timeout(REQUEST_TIMEOUT)
            
            # Load URL
            driver.get(SOURCE_URL)
            
            # Pause to allow Cloudflare's "Just a moment" JS verification to complete
            time.sleep(6)
            
            # Extract the raw HTML after the page has fully loaded
            html = driver.page_source
            driver.quit()
            return html
            
        except Exception as e:
            if driver:
                driver.quit()
            if attempt == MAX_RETRIES - 1:
                raise ConnectionError(f"Selenium failed to bypass protection after {MAX_RETRIES} attempts. Error: {e}")
            time.sleep(3)
            
    return ""

def extract_price(price_str: str) -> float:
    """
    Extracts the upper price band or exact price from a string.
    """
    if not price_str or price_str.strip() == '' or '--' in price_str:
        return 0.0
    
    if '-' in price_str:
        price_str = price_str.split('-')[-1]
        
    match = re.search(r'\d+\.?\d*', price_str.replace(',', ''))
    if match:
        return float(match.group())
    return 0.0

def extract_gmp_data(gmp_str: str, issue_price: float) -> Tuple[float, float]:
    """
    Extracts GMP value and GMP percentage.
    """
    if not gmp_str or gmp_str.strip() == '' or '--' in gmp_str:
        return 0.0, 0.0

    gmp_value = 0.0
    gmp_pct = 0.0

    val_match = re.search(r'₹\s*(-?\d+\.?\d*)', gmp_str)
    if val_match:
        gmp_value = float(val_match.group(1))
    else:
        fallback_match = re.search(r'^-?\d+\.?\d*', gmp_str.replace(',', '').strip())
        if fallback_match:
            gmp_value = float(fallback_match.group())

    pct_match = re.search(r'\(([-+]?\d+\.?\d*)%\)', gmp_str)
    if pct_match:
        gmp_pct = float(pct_match.group(1))
    else:
        if issue_price > 0:
            gmp_pct = round((gmp_value / issue_price) * 100, 2)

    return gmp_value, gmp_pct

def get_ipo_data() -> pd.DataFrame:
    """
    Scrapes the Mainboard IPO GMP table using robust column mapping.
    """
    html = fetch_html()
    soup = BeautifulSoup(html, 'html.parser')
    
    tables = soup.find_all('table')
    target_table = None
    
    # Ultra-robust table identification by flattening all text inside the table
    for table in tables:
        table_text = table.get_text(separator=' ').upper()
        if 'GMP' in table_text and 'PRICE' in table_text and 'NAME' in table_text:
            target_table = table
            break
            
    if not target_table:
        raise ValueError("Could not locate the IPO GMP table. The website structure may have changed, or the page did not load correctly.")
        
    headers = target_table.find('thead')
    if headers:
        header_cols = [th.text.strip().lower() for th in headers.find_all('th')]
    else:
        first_row = target_table.find('tr')
        header_cols = [th.text.strip().lower() for th in first_row.find_all(['th', 'td'])]

    col_map = {
        'ipo': next((i for i, h in enumerate(header_cols) if 'name' in h or 'ipo' in h), 0),
        'gmp': next((i for i, h in enumerate(header_cols) if 'gmp' in h and 'updated' not in h), 1),
        'sub': next((i for i, h in enumerate(header_cols) if 'sub' in h), 3),
        'price': next((i for i, h in enumerate(header_cols) if 'price' in h), 4),
        'open': next((i for i, h in enumerate(header_cols) if 'open' in h), 7),
        'close': next((i for i, h in enumerate(header_cols) if 'close' in h), 8),
        'listing': next((i for i, h in enumerate(header_cols) if 'listing' in h), 10),
        'updated': next((i for i, h in enumerate(header_cols) if 'updated' in h), 11),
    }

    rows = target_table.find('tbody').find_all('tr') if target_table.find('tbody') else target_table.find_all('tr')[1:]
    
    parsed_data: List[Dict[str, Any]] = []
    
    for row in rows:
        cols = row.find_all('td')
        if len(cols) < 5: 
            continue
            
        def get_col_text(idx: int) -> str:
            return cols[idx].text.strip() if 0 <= idx < len(cols) else "-"

        raw_name = get_col_text(col_map['ipo'])
        raw_price = get_col_text(col_map['price'])
        raw_gmp = get_col_text(col_map['gmp'])
        
        if ' SME' in raw_name.upper():
            continue
            
        clean_name = raw_name.split(' IPO')[0].strip() if ' IPO' in raw_name else raw_name.strip()
        issue_price = extract_price(raw_price)
        gmp_value, gmp_pct = extract_gmp_data(raw_gmp, issue_price)
        
        parsed_data.append({
            "IPO Name": clean_name,
            "Issue Price": issue_price,
            "GMP": gmp_value,
            "GMP Percentage": gmp_pct,
            "Subscription": get_col_text(col_map['sub']),
            "Open Date": get_col_text(col_map['open']),
            "Close Date": get_col_text(col_map['close']),
            "Listing Date": get_col_text(col_map['listing']),
            "Updated On": get_col_text(col_map['updated'])
        })
            
    return pd.DataFrame(parsed_data)

def filter_ipos(df: pd.DataFrame, threshold: float) -> pd.DataFrame:
    """
    Filters the DataFrame for IPOs above the threshold and sorts them.
    """
    if df.empty:
        return df
        
    filtered_df = df[df['GMP Percentage'] > threshold].copy()
    filtered_df = filtered_df.sort_values(by='GMP Percentage', ascending=False)
    
    return filtered_df