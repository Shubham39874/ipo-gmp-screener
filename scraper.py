import re
import time
import shutil
import platform
import datetime
import requests
import difflib
from typing import List, Dict, Any, Tuple, Optional
from bs4 import BeautifulSoup
import pandas as pd
import cloudscraper

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options

# Import webdriver_manager for local runs
from webdriver_manager.chrome import ChromeDriverManager

from config import SOURCE_URL, REQUEST_TIMEOUT, MAX_RETRIES

# Explicit Indian Standard Time (IST = UTC+5:30) definition
IST_TIMEZONE = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def get_today_ist() -> datetime.date:
    """Returns today's date strictly in Indian Standard Time (IST)."""
    return datetime.datetime.now(IST_TIMEZONE).date()


def _parse_vertical_subscription_table(table) -> Tuple[Optional[str], Optional[str]]:
    """Extracts QIB (x) and Retail (x) from IPO Watch's new vertical Category table."""
    rows = table.find_all('tr')
    if len(rows) < 2:
        return None, None

    headers = [col.get_text(strip=True).lower() for col in rows[0].find_all(['th', 'td'])]
    cat_idx = next((i for i, h in enumerate(headers) if 'category' in h), -1)
    sub_idx = next((i for i, h in enumerate(headers) if 'subscription' in h or '(x)' in h), -1)

    if cat_idx == -1 or sub_idx == -1:
        return None, None

    qib_val, ret_val = None, None
    for row in rows[1:]:
        cols = [col.get_text(strip=True) for col in row.find_all(['td', 'th'])]
        if len(cols) <= max(cat_idx, sub_idx):
            continue
        category = cols[cat_idx].lower()
        value = cols[sub_idx]

        if category.startswith('qib') and qib_val is None:
            qib_val = value
        elif ('retail' in category or category.startswith('rii')) and ret_val is None:
            ret_val = value

    return qib_val, ret_val


def _find_ipo_name_for_table(table) -> Optional[str]:
    """Finds the IPO name heading/label placed above a vertical subscription table."""
    # Walk previous headings and skip generic section titles
    generic_titles = {'subscription status', 'ipo subscription status', 'live ipo subscription status'}
    for prev in table.find_all_previous(['h1', 'h2', 'h3', 'h4'], limit=6):
        text = prev.get_text(" ", strip=True)
        if not text:
            continue
        lower = text.lower()
        if lower in generic_titles or lower.startswith('subscription'):
            continue
        clean = re.sub(r'\b(IPO|Subscription|Status|Ltd\.?|Limited)\b', '', text, flags=re.IGNORECASE).strip(" -|:")
        if clean:
            return clean
    return None


def _fetch_single_ipo_subscription(scraper, ipo_name: str) -> Tuple[str, str]:
    """Fallback: fetches QIB and Retail directly from ipowatch.in/<slug>-ipo-subscription-status/."""
    slug = re.sub(r'[^a-z0-9]+', '-', ipo_name.lower()).strip('-')
    url = f"https://ipowatch.in/{slug}-ipo-subscription-status/"
    try:
        res = scraper.get(url, timeout=12)
        if res.status_code != 200:
            return 'N/A', 'N/A'
        soup = BeautifulSoup(res.text, 'html.parser')
        for table in soup.find_all('table'):
            qib_val, ret_val = _parse_vertical_subscription_table(table)
            if qib_val or ret_val:
                return qib_val or 'N/A', ret_val or 'N/A'
    except Exception as e:
        print(f"Fallback fetch failed for {ipo_name} ({url}): {e}")
    return 'N/A', 'N/A'


def get_ipowatch_subscription_data() -> pd.DataFrame:
    """Scrapes QIB and Retail data from IPO Watch (supports both new vertical cards and old summary table)."""
    url = "https://ipowatch.in/ipo-subscription-status-today/"

    scraper = cloudscraper.create_scraper(
        browser={
            'browser': 'chrome',
            'platform': 'windows',
            'desktop': True
        }
    )

    try:
        res = scraper.get(url, timeout=20)
        res.raise_for_status()
        soup = BeautifulSoup(res.text, 'html.parser')

        vertical_data = []
        horizontal_data = []

        for table in soup.find_all('table'):
            rows = table.find_all('tr')
            if not rows:
                continue

            # 1. Try NEW vertical card layout (Category | Subscription (x) | ...)
            qib_val, ret_val = _parse_vertical_subscription_table(table)
            if qib_val or ret_val:
                ipo_name = _find_ipo_name_for_table(table)
                if ipo_name:
                    vertical_data.append({
                        'IPO': ipo_name,
                        'QIB (x)': qib_val or 'N/A',
                        'Retail (x)': ret_val or 'N/A'
                    })
                continue

            # 2. Fallback to OLD horizontal summary table layout
            headers = [col.get_text(strip=True).lower() for col in rows[0].find_all(['th', 'td'])]
            qib_idx = next((i for i, h in enumerate(headers) if 'qib' in h), -1)
            ret_idx = next((i for i, h in enumerate(headers) if 'retail' in h), -1)
            ipo_idx = next((i for i, h in enumerate(headers) if 'ipo' in h or 'name' in h), 0)

            if qib_idx != -1 and ret_idx != -1:
                for row in rows[1:]:
                    cols = [col.get_text(strip=True) for col in row.find_all(['td', 'th'])]
                    if len(cols) > max(qib_idx, ret_idx, ipo_idx):
                        clean_ipo_name = cols[ipo_idx].replace('IPO', '').strip()
                        horizontal_data.append({
                            'IPO': clean_ipo_name,
                            'QIB (x)': cols[qib_idx],
                            'Retail (x)': cols[ret_idx]
                        })

        if vertical_data:
            return pd.DataFrame(vertical_data)
        if horizontal_data:
            return pd.DataFrame(horizontal_data)

    except Exception as e:
        print(f"Cloudscraper failed for IPO Watch: {e}")

    return pd.DataFrame(columns=['IPO', 'QIB (x)', 'Retail (x)'])


def fetch_html() -> str:
    """Fetches HTML using headless Selenium."""
    options = Options()
    options.add_argument("--headless")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
    options.add_argument("--disable-blink-features=AutomationControlled")

    if platform.system() == "Linux":
        chromium_path = shutil.which("chromium") or shutil.which("chromium-browser") or "/usr/bin/chromium"
        chromedriver_path = shutil.which("chromedriver") or "/usr/bin/chromedriver"

        options.binary_location = chromium_path
        service = Service(chromedriver_path)
    else:
        service = Service(ChromeDriverManager().install())

    for attempt in range(MAX_RETRIES):
        driver = None
        try:
            driver = webdriver.Chrome(service=service, options=options)
            driver.set_page_load_timeout(REQUEST_TIMEOUT)
            driver.get(SOURCE_URL)
            time.sleep(8)

            html = driver.page_source
            if "GMP" in html.upper() and "PRICE" in html.upper():
                driver.quit()
                return html
            else:
                driver.quit()
                time.sleep(5)
        except Exception as e:
            if driver:
                driver.quit()
            if attempt == MAX_RETRIES - 1:
                raise ConnectionError(f"Selenium failed after {MAX_RETRIES} attempts. Error: {e}")
            time.sleep(3)
    return ""


def clean_date_string(date_str: str) -> str:
    if not date_str or date_str.strip() in ['', '--', '-']:
        return "-"
    # Match dates even when concatenated with text like '18-NovGMP: 18'
    match = re.search(
        r'\b\d{1,2}[-/\s](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)(?:[-/\s]\d{2,4})?|\b\d{1,2}[-/\s]\d{1,2}(?:[-/\s]\d{2,4})?\b',
        date_str.strip(),
        flags=re.IGNORECASE,
    )
    if match:
        return match.group(0).strip()
    return date_str.strip()


def parse_ipo_date(date_str: str, default_year: Optional[int] = None) -> Optional[datetime.date]:
    if not date_str or not isinstance(date_str, str) or date_str.strip() in ['', '--', '-']:
        return None
    date_clean = clean_date_string(date_str)
    match = re.search(r'(\d{1,2})[-/\s]([A-Za-z]{3}|\d{1,2})(?:[-/\s](\d{2,4}))?', date_clean)
    if not match:
        return None

    day = int(match.group(1))
    month_val = match.group(2)
    year_val = match.group(3)
    today = get_today_ist()
    if default_year is None:
        default_year = today.year

    year = int(year_val) if year_val else default_year
    if year < 100:
        year += 2000

    month_names = {
        'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6,
        'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12
    }

    if month_val.lower()[:3] in month_names:
        month = month_names[month_val.lower()[:3]]
    else:
        try:
            month = int(month_val)
        except ValueError:
            return None

    try:
        parsed_date = datetime.date(year, month, day)
        if not year_val:
            if today.month == 12 and month == 1:
                parsed_date = datetime.date(today.year + 1, month, day)
            elif today.month == 1 and month == 12:
                parsed_date = datetime.date(today.year - 1, month, day)
        return parsed_date
    except ValueError:
        return None


def is_ipo_currently_open(open_date_str: str, close_date_str: str, target_date: Optional[datetime.date] = None) -> bool:
    if target_date is None:
        target_date = get_today_ist()
    open_date = parse_ipo_date(open_date_str)
    close_date = parse_ipo_date(close_date_str)
    if not open_date or not close_date:
        return False
    return open_date <= target_date <= close_date


def extract_price(price_str: str) -> float:
    if not price_str or price_str.strip() == '' or '--' in price_str:
        return 0.0
    if '-' in price_str:
        price_str = price_str.split('-')[-1]
    match = re.search(r'\d+\.?\d*', price_str.replace(',', ''))
    if match:
        return float(match.group())
    return 0.0


def extract_gmp_data(gmp_str: str, issue_price: float) -> Tuple[float, float]:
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
    """Scrapes the Mainboard IPO GMP table, fetches subscription metrics, and merges them."""
    html = fetch_html()
    soup = BeautifulSoup(html, 'html.parser')
    tables = soup.find_all('table')
    target_table = None

    for table in tables:
        table_text = table.get_text(separator=' ').upper()
        if 'GMP' in table_text and 'PRICE' in table_text and 'NAME' in table_text:
            target_table = table
            break

    if not target_table:
        raise ValueError("Could not locate the IPO GMP table.")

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
            "Open Date": clean_date_string(get_col_text(col_map['open'])),
            "Close Date": clean_date_string(get_col_text(col_map['close'])),
            "Listing Date": clean_date_string(get_col_text(col_map['listing'])),
            "Updated On": get_col_text(col_map['updated'])
        })

    main_df = pd.DataFrame(parsed_data)

    # Merge QIB and Retail Data with Fuzzy Matching + Per-IPO Fallback for open IPOs
    sub_df = get_ipowatch_subscription_data()
    fallback_scraper = None
    qib_list = []
    retail_list = []

    sub_ipos = sub_df['IPO'].astype(str).tolist() if not sub_df.empty else []

    for _, row in main_df.iterrows():
        ipo_name = str(row['IPO Name'])
        qib_val, ret_val = 'N/A', 'N/A'

        if sub_ipos:
            matches = difflib.get_close_matches(ipo_name, sub_ipos, n=1, cutoff=0.5)
            if not matches:
                for s_ipo in sub_ipos:
                    if s_ipo.lower() in ipo_name.lower() or ipo_name.lower() in s_ipo.lower():
                        matches = [s_ipo]
                        break
            if matches:
                match_row = sub_df[sub_df['IPO'] == matches[0]].iloc[0]
                qib_val = match_row['QIB (x)']
                ret_val = match_row['Retail (x)']

        # If still N/A and the IPO is currently open, fetch its dedicated IPO Watch subscription page
        if qib_val == 'N/A' and is_ipo_currently_open(str(row['Open Date']), str(row['Close Date'])):
            if fallback_scraper is None:
                fallback_scraper = cloudscraper.create_scraper(
                    browser={'browser': 'chrome', 'platform': 'windows', 'desktop': True}
                )
            qib_val, ret_val = _fetch_single_ipo_subscription(fallback_scraper, ipo_name)

        qib_list.append(qib_val)
        retail_list.append(ret_val)

    main_df['QIB (x)'] = qib_list
    main_df['Retail (x)'] = retail_list

    # Enforce strict column ordering for Streamlit UI
    col_order = ['IPO Name', 'Issue Price', 'GMP', 'GMP Percentage', 'QIB (x)', 'Retail (x)', 'Subscription', 'Open Date', 'Close Date', 'Listing Date', 'Updated On']
    main_df = main_df[[c for c in col_order if c in main_df.columns]]

    return main_df


def filter_ipos(df: pd.DataFrame, threshold: float = 0.0, only_open: bool = True, target_date: Optional[datetime.date] = None) -> pd.DataFrame:
    if df.empty:
        return df
    if target_date is None:
        target_date = get_today_ist()

    filtered_df = df.copy()

    if only_open:
        is_open_mask = filtered_df.apply(
            lambda row: is_ipo_currently_open(str(row.get('Open Date', '')), str(row.get('Close Date', '')), target_date),
            axis=1
        )
        filtered_df = filtered_df[is_open_mask]

    if threshold > 0.0:
        filtered_df = filtered_df[filtered_df['GMP Percentage'] >= threshold]

    filtered_df = filtered_df.sort_values(by='GMP Percentage', ascending=False).reset_index(drop=True)
    return filtered_df