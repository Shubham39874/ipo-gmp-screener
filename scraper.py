import re
import time
import shutil
import platform
import datetime
import difflib
from typing import List, Dict, Any, Tuple, Optional
from bs4 import BeautifulSoup
import pandas as pd

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.common.by import By

from webdriver_manager.chrome import ChromeDriverManager

from config import SOURCE_URL, REQUEST_TIMEOUT, MAX_RETRIES

# Explicit Indian Standard Time (IST = UTC+5:30) definition
IST_TIMEZONE = datetime.timezone(datetime.timedelta(hours=5, minutes=30))

INVESTORGAIN_GMP_URL = SOURCE_URL or "https://www.investorgain.com/report/ipo-gmp-live/331/"
INVESTORGAIN_SUB_URL = "https://www.investorgain.com/report/ipo-subscription-live/333/ipo/"


def get_today_ist() -> datetime.date:
    """Returns today's date strictly in Indian Standard Time (IST)."""
    return datetime.datetime.now(IST_TIMEZONE).date()


def _create_driver() -> webdriver.Chrome:
    """Creates a single configured headless Chrome WebDriver."""
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1920,1080")
    options.add_argument(
        "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    )
    options.add_argument("--disable-blink-features=AutomationControlled")

    if platform.system() == "Linux":
        chromium_path = shutil.which("chromium") or shutil.which("chromium-browser") or "/usr/bin/chromium"
        chromedriver_path = shutil.which("chromedriver") or "/usr/bin/chromedriver"
        options.binary_location = chromium_path
        service = Service(chromedriver_path)
    else:
        service = Service(ChromeDriverManager().install())

    driver = webdriver.Chrome(service=service, options=options)
    driver.set_page_load_timeout(REQUEST_TIMEOUT)
    return driver


def fetch_investorgain_pages() -> Tuple[str, str]:
    """Fetches both InvestorGain GMP and Subscription pages using a single Selenium session."""
    for attempt in range(MAX_RETRIES):
        driver = None
        try:
            driver = _create_driver()

            # 1. Load GMP / Mainboard IPO table
            driver.get(INVESTORGAIN_GMP_URL)
            WebDriverWait(driver, 15).until(
                lambda d: d.find_elements(By.TAG_NAME, "table")
                and "PRICE" in d.page_source.upper()
                and "NAME" in d.page_source.upper()
            )
            time.sleep(1.5)
            gmp_html = driver.page_source

            # 2. Load Live Subscription table (QIB & RII) in the same browser session
            sub_html = ""
            try:
                driver.get(INVESTORGAIN_SUB_URL)
                WebDriverWait(driver, 15).until(
                    lambda d: d.find_elements(By.TAG_NAME, "table")
                    and "QIB" in d.page_source.upper()
                )
                time.sleep(1.5)
                sub_html = driver.page_source
            except Exception as sub_err:
                print(f"DEBUG: Could not load InvestorGain subscription page: {sub_err}")

            driver.quit()
            return gmp_html, sub_html

        except Exception as e:
            if driver:
                driver.quit()
            if attempt == MAX_RETRIES - 1:
                raise ConnectionError(f"Selenium failed after {MAX_RETRIES} attempts. Error: {e}")
            time.sleep(2)

    return "", ""


def parse_investorgain_subscription_data(sub_html: str) -> pd.DataFrame:
    """Parses QIB and Retail (RII) subscription metrics from InvestorGain's subscription report."""
    if not sub_html:
        return pd.DataFrame(columns=["IPO", "QIB (x)", "Retail (x)"])

    soup = BeautifulSoup(sub_html, "html.parser")
    target_table = None

    for table in soup.find_all("table"):
        text_upper = table.get_text(" ").upper()
        if "QIB" in text_upper and ("RII" in text_upper or "RETAIL" in text_upper):
            target_table = table
            break

    if not target_table:
        print("DEBUG: Could not locate InvestorGain subscription table.")
        return pd.DataFrame(columns=["IPO", "QIB (x)", "Retail (x)"])

    thead = target_table.find("thead")
    if thead:
        header_cols = [th.get_text(" ", strip=True).lower() for th in thead.find_all(["th", "td"])]
    else:
        first_row = target_table.find("tr")
        header_cols = [th.get_text(" ", strip=True).lower() for th in first_row.find_all(["th", "td"])]

    ipo_idx = next((i for i, h in enumerate(header_cols) if "name" in h or "ipo" in h or "company" in h), 0)
    qib_idx = next((i for i, h in enumerate(header_cols) if "qib" in h), -1)
    ret_idx = next((i for i, h in enumerate(header_cols) if "rii" in h or "retail" in h), -1)

    if qib_idx == -1 or ret_idx == -1:
        print(f"DEBUG: Missing QIB/RII headers in InvestorGain subscription table: {header_cols}")
        return pd.DataFrame(columns=["IPO", "QIB (x)", "Retail (x)"])

    rows = target_table.find("tbody").find_all("tr") if target_table.find("tbody") else target_table.find_all("tr")[1:]
    data = []

    for row in rows:
        cols = [td.get_text(" ", strip=True) for td in row.find_all(["td", "th"])]
        if len(cols) <= max(ipo_idx, qib_idx, ret_idx):
            continue

        raw_name = cols[ipo_idx]
        if not raw_name or "search" in raw_name.lower():
            continue

        clean_name = re.split(r"\bIPO\b|GMP:", raw_name, flags=re.IGNORECASE)[0].strip()
        qib_val = cols[qib_idx].strip() or "N/A"
        ret_val = cols[ret_idx].strip() or "N/A"

        if clean_name:
            data.append({
                "IPO": clean_name,
                "QIB (x)": qib_val,
                "Retail (x)": ret_val,
            })

    return pd.DataFrame(data) if data else pd.DataFrame(columns=["IPO", "QIB (x)", "Retail (x)"])


def clean_date_string(date_str: str) -> str:
    if not date_str or date_str.strip() in ["", "--", "-"]:
        return "-"
    match = re.search(
        r"\b\d{1,2}[-/\s](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)(?:[-/\s]\d{2,4})?|\b\d{1,2}[-/\s]\d{1,2}(?:[-/\s]\d{2,4})?\b",
        date_str.strip(),
        flags=re.IGNORECASE,
    )
    if match:
        return match.group(0).strip()
    return date_str.strip()


def parse_ipo_date(date_str: str, default_year: Optional[int] = None) -> Optional[datetime.date]:
    if not date_str or not isinstance(date_str, str) or date_str.strip() in ["", "--", "-"]:
        return None
    date_clean = clean_date_string(date_str)
    match = re.search(r"(\d{1,2})[-/\s]([A-Za-z]{3}|\d{1,2})(?:[-/\s](\d{2,4}))?", date_clean)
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
        "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
        "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12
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
    if not price_str or price_str.strip() == "" or "--" in price_str:
        return 0.0
    if "-" in price_str:
        price_str = price_str.split("-")[-1]
    match = re.search(r"\d+\.?\d*", price_str.replace(",", ""))
    if match:
        return float(match.group())
    return 0.0


def extract_gmp_data(gmp_str: str, issue_price: float) -> Tuple[float, float]:
    if not gmp_str or gmp_str.strip() == "" or "--" in gmp_str or gmp_str.strip() == "-":
        return float("nan"), float("nan")
    # ... rest of function unchanged ...
    gmp_value = 0.0
    gmp_pct = 0.0
    val_match = re.search(r"₹\s*(-?\d+\.?\d*)", gmp_str)
    if val_match:
        gmp_value = float(val_match.group(1))
    else:
        fallback_match = re.search(r"^-?\d+\.?\d*", gmp_str.replace(",", "").strip())
        if fallback_match:
            gmp_value = float(fallback_match.group())

    pct_match = re.search(r"\(([-+]?\d+\.?\d*)%\)", gmp_str)
    if pct_match:
        gmp_pct = float(pct_match.group(1))
    elif issue_price > 0:
        gmp_pct = round((gmp_value / issue_price) * 100, 2)
    return gmp_value, gmp_pct


def get_ipo_data() -> pd.DataFrame:
    """Scrapes InvestorGain Mainboard IPO GMP and Subscription tables, then merges them."""
    gmp_html, sub_html = fetch_investorgain_pages()

    soup = BeautifulSoup(gmp_html, "html.parser")
    tables = soup.find_all("table")
    target_table = None

    # Locate the main IPO table even if InvestorGain hides the 'GMP' column header
    for table in tables:
        table_text = table.get_text(separator=" ").upper()
        if "NAME" in table_text and "PRICE" in table_text and ("OPEN" in table_text or "LISTING" in table_text or "GMP" in table_text):
            target_table = table
            break

    if not target_table:
        raise ValueError("Could not locate the IPO GMP table.")

    headers = target_table.find("thead")
    if headers:
        header_cols = [th.get_text(" ", strip=True).lower() for th in headers.find_all(["th", "td"])]
    else:
        first_row = target_table.find("tr")
        header_cols = [th.get_text(" ", strip=True).lower() for th in first_row.find_all(["th", "td"])]

    col_map = {
        "ipo": next((i for i, h in enumerate(header_cols) if "name" in h or "ipo" in h), 0),
        "gmp": next((i for i, h in enumerate(header_cols) if "gmp" in h and "updated" not in h), -1),
        "sub": next((i for i, h in enumerate(header_cols) if "sub" in h), -1),
        "price": next((i for i, h in enumerate(header_cols) if "price" in h), -1),
        "open": next((i for i, h in enumerate(header_cols) if "open" in h), -1),
        "close": next((i for i, h in enumerate(header_cols) if "close" in h), -1),
        "listing": next((i for i, h in enumerate(header_cols) if "listing" in h), -1),
        "updated": next((i for i, h in enumerate(header_cols) if "updated" in h), -1),
    }

    rows = target_table.find("tbody").find_all("tr") if target_table.find("tbody") else target_table.find_all("tr")[1:]
    parsed_data: List[Dict[str, Any]] = []

    for row in rows:
        cols = row.find_all("td")
        if len(cols) < 5:
            continue

        def get_col_text(idx: int) -> str:
            return cols[idx].get_text(" ", strip=True) if 0 <= idx < len(cols) else "-"

        raw_name = get_col_text(col_map["ipo"])
        raw_price = get_col_text(col_map["price"])
        raw_gmp = get_col_text(col_map["gmp"]) if col_map["gmp"] != -1 else "-"

        if " SME" in raw_name.upper():
            continue

        clean_name = re.split(r"\bIPO\b", raw_name, flags=re.IGNORECASE)[0].strip()
        issue_price = extract_price(raw_price)
        gmp_value, gmp_pct = extract_gmp_data(raw_gmp, issue_price)

        parsed_data.append({
            "IPO Name": clean_name,
            "Issue Price": issue_price,
            "GMP": gmp_value,
            "GMP Percentage": gmp_pct,
            "Subscription": get_col_text(col_map["sub"]),
            "Open Date": clean_date_string(get_col_text(col_map["open"])),
            "Close Date": clean_date_string(get_col_text(col_map["close"])),
            "Listing Date": clean_date_string(get_col_text(col_map["listing"])),
            "Updated On": get_col_text(col_map["updated"]),
        })

    main_df = pd.DataFrame(parsed_data)

    # Merge QIB and Retail (RII) data from InvestorGain Subscription page
    sub_df = parse_investorgain_subscription_data(sub_html)
    qib_list = []
    retail_list = []

    if not sub_df.empty and not main_df.empty:
        sub_ipos = sub_df["IPO"].astype(str).tolist()
        for ipo_name in main_df["IPO Name"]:
            matches = difflib.get_close_matches(str(ipo_name), sub_ipos, n=1, cutoff=0.5)
            if not matches:
                for s_ipo in sub_ipos:
                    if s_ipo.lower() in str(ipo_name).lower() or str(ipo_name).lower() in s_ipo.lower():
                        matches = [s_ipo]
                        break
            if matches:
                match_row = sub_df[sub_df["IPO"] == matches[0]].iloc[0]
                qib_list.append(match_row["QIB (x)"])
                retail_list.append(match_row["Retail (x)"])
            else:
                qib_list.append("N/A")
                retail_list.append("N/A")
    else:
        qib_list = ["N/A"] * len(main_df)
        retail_list = ["N/A"] * len(main_df)

    main_df["QIB (x)"] = qib_list
    main_df["Retail (x)"] = retail_list

    col_order = [
        "IPO Name", "Issue Price", "GMP", "GMP Percentage",
        "QIB (x)", "Retail (x)", "Subscription",
        "Open Date", "Close Date", "Listing Date", "Updated On"
    ]
    main_df = main_df[[c for c in col_order if c in main_df.columns]]

    return main_df


def filter_ipos(
    df: pd.DataFrame,
    threshold: float = 0.0,
    only_open: bool = True,
    target_date: Optional[datetime.date] = None,
) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame() if df is None else df

    if target_date is None:
        target_date = get_today_ist()

    filtered_df = df.copy()

    if only_open:
        is_open_mask = filtered_df.apply(
            lambda row: is_ipo_currently_open(
                str(row.get("Open Date", "")),
                str(row.get("Close Date", "")),
                target_date,
            ),
            axis=1,
        )
        filtered_df = filtered_df[is_open_mask]

    gmp_pct_numeric = pd.to_numeric(filtered_df["GMP Percentage"], errors="coerce")
    if threshold > 0.0:
        filtered_df = filtered_df[gmp_pct_numeric >= threshold]

    filtered_df = filtered_df.sort_values(
        by="GMP Percentage", ascending=False, na_position="last"
    ).reset_index(drop=True)

    return filtered_df