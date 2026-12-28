import datetime
import difflib
import math
import platform
import re
import shutil
import time
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import requests
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager

from config import MAX_RETRIES, REQUEST_TIMEOUT, SOURCE_URL

# Explicit Indian Standard Time (IST = UTC+5:30) definition
IST_TIMEZONE = datetime.timezone(datetime.timedelta(hours=5, minutes=30))

INVESTORGAIN_GMP_URL = (
    SOURCE_URL or "https://www.investorgain.com/report/ipo-gmp-live/331/"
)
INVESTORGAIN_SUB_URL = (
    "https://www.investorgain.com/report/ipo-subscription-live/333/ipo/"
)
IPO360_URL = "https://www.ipo360.in/"

HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def get_today_ist() -> datetime.date:
    """Returns today's date strictly in Indian Standard Time (IST)."""
    return datetime.datetime.now(IST_TIMEZONE).date()


def _normalize_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(name).lower()).strip()


def _match_ipo_name(target: str, candidates: List[str]) -> Optional[str]:
    """Case-insensitive exact, substring, and fuzzy matcher for IPO names."""
    if not candidates:
        return None

    norm_target = _normalize_name(target)
    if not norm_target:
        return None

    norm_map = {_normalize_name(c): c for c in candidates if _normalize_name(c)}

    # 1. Exact normalized match
    if norm_target in norm_map:
        return norm_map[norm_target]

    # 2. Substring match (e.g. 'shriram food' in 'shriram food industry')
    for norm_cand, orig_cand in norm_map.items():
        if min(len(norm_cand), len(norm_target)) >= 4 and (
            norm_cand in norm_target or norm_target in norm_cand
        ):
            return orig_cand

    # 3. Fuzzy match fallback
    close = difflib.get_close_matches(
        norm_target, list(norm_map.keys()), n=1, cutoff=0.55
    )
    if close:
        return norm_map[close[0]]

    return None


def _clean_size_string(size_str: str) -> str:
    if not size_str:
        return "N/A"
    cleaned = re.sub(r"\s+", " ", str(size_str)).strip()
    if cleaned.upper() in {"", "-", "--", "N/A", "NA", "TBA"}:
        return "N/A"
    return cleaned


def _create_driver() -> webdriver.Chrome:
    """Creates a single configured headless Chrome WebDriver."""
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1920,1080")
    options.add_argument(f"user-agent={HTTP_HEADERS['User-Agent']}")
    options.add_argument("--disable-blink-features=AutomationControlled")

    if platform.system() == "Linux":
        chromium_path = (
            shutil.which("chromium")
            or shutil.which("chromium-browser")
            or "/usr/bin/chromium"
        )
        chromedriver_path = (
            shutil.which("chromedriver") or "/usr/bin/chromedriver"
        )
        options.binary_location = chromium_path
        service = Service(chromedriver_path)
    else:
        service = Service(ChromeDriverManager().install())

    driver = webdriver.Chrome(service=service, options=options)
    driver.set_page_load_timeout(REQUEST_TIMEOUT)
    return driver


def _dismiss_ipo360_notice(driver: webdriver.Chrome) -> None:
    """Dismisses IPO360's GMP disclaimer modal ('I Understand & Continue') if present."""
    try:
        buttons = driver.find_elements(
            By.XPATH,
            "//button[contains(translate(normalize-space(.), "
            "'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'understand')]",
        )
        for btn in buttons:
            if btn.is_displayed():
                btn.click()
                time.sleep(0.5)
                break
    except Exception:
        pass


def _fetch_ipo360_fast() -> str:
    """Tries a lightweight HTTP request for ipo360.in before falling back to Selenium."""
    try:
        res = requests.get(IPO360_URL, headers=HTTP_HEADERS, timeout=12)
        if res.status_code == 200:
            upper_text = res.text.upper()
            if (
                "<TABLE" in upper_text
                and "GMP" in upper_text
                and "SIZE" in upper_text
                and "COMPANY" in upper_text
            ):
                return res.text
    except Exception as e:
        print(f"DEBUG: Fast HTTP fetch for ipo360.in skipped: {e}")
    return ""


def fetch_all_pages() -> Tuple[str, str, str]:
    """Fetches InvestorGain main/subscription tables and IPO360 calendar table."""
    ipo360_html = _fetch_ipo360_fast()

    for attempt in range(MAX_RETRIES):
        driver = None
        try:
            driver = _create_driver()

            # 1. Load InvestorGain Mainboard IPO table
            driver.get(INVESTORGAIN_GMP_URL)
            WebDriverWait(driver, 15).until(
                lambda d: d.find_elements(By.TAG_NAME, "table")
                and "PRICE" in d.page_source.upper()
                and "NAME" in d.page_source.upper()
            )
            time.sleep(1.5)
            ig_main_html = driver.page_source

            # 2. Load InvestorGain Live Subscription table (QIB & RII)
            ig_sub_html = ""
            try:
                driver.get(INVESTORGAIN_SUB_URL)
                WebDriverWait(driver, 15).until(
                    lambda d: d.find_elements(By.TAG_NAME, "table")
                    and "QIB" in d.page_source.upper()
                )
                time.sleep(1.5)
                ig_sub_html = driver.page_source
            except Exception as sub_err:
                print(
                    f"DEBUG: Could not load InvestorGain subscription page: {sub_err}"
                )

            # 3. Fallback: load ipo360.in in the same Selenium session if HTTP fetch missed it
            if not ipo360_html:
                try:
                    driver.get(IPO360_URL)
                    _dismiss_ipo360_notice(driver)
                    WebDriverWait(driver, 15).until(
                        lambda d: d.find_elements(By.TAG_NAME, "table")
                        and "GMP" in d.page_source.upper()
                        and "SIZE" in d.page_source.upper()
                    )
                    _dismiss_ipo360_notice(driver)
                    time.sleep(1.0)
                    ipo360_html = driver.page_source
                except Exception as gmp_err:
                    print(
                        f"DEBUG: Could not load ipo360.in GMP table: {gmp_err}"
                    )

            return ig_main_html, ig_sub_html, ipo360_html

        except Exception as e:
            if attempt == MAX_RETRIES - 1:
                raise ConnectionError(
                    f"Selenium failed after {MAX_RETRIES} attempts. Error: {e}"
                )
            time.sleep(2)
        finally:
            if driver:
                driver.quit()

    return "", "", ipo360_html


def _extract_ipo360_company_name(cell) -> str:
    """Extracts the clean company name from IPO360's COMPANY cell."""
    skip_labels = {
        "MAINBOARD",
        "SME",
        "MB",
        "OPEN",
        "UPCOMING",
        "CLOSED",
        "LISTED",
    }
    parts = [s.strip() for s in cell.stripped_strings if s.strip()]
    raw_name = ""
    for part in parts:
        upper = part.upper()
        if upper in skip_labels:
            continue
        if len(part) <= 2 and part.isalpha() and part.isupper():
            continue
        raw_name = part
        break

    if not raw_name:
        raw_name = cell.get_text(" ", strip=True)

    return re.split(r"\bIPO\b", raw_name, flags=re.IGNORECASE)[0].strip()


def extract_gmp_data(
    gmp_str: str, issue_price: float = 0.0
) -> Tuple[float, float]:
    """Parses GMP ₹ value and % from formats like '₹5.47 (5.2%)', '₹0 (0.0%)', or '₹-3 (-2.3%)'."""
    if not gmp_str:
        return float("nan"), float("nan")

    cleaned = (
        str(gmp_str)
        .replace(",", "")
        .replace("\u2212", "-")  # Unicode minus
        .replace("\u2013", "-")  # en-dash
        .replace("\u2014", "-")  # em-dash
        .strip()
    )
    if (
        cleaned.upper() in {"", "-", "--", "N/A", "NA", "TBA"}
        or re.fullmatch(r"-+", cleaned)
    ):
        return float("nan"), float("nan")

    gmp_value = float("nan")
    gmp_pct = float("nan")

    val_match = re.search(r"(-?)\s*₹\s*(-?\d+(?:\.\d+)?)", cleaned)
    if val_match:
        sign = (
            "-"
            if val_match.group(1) == "-" or val_match.group(2).startswith("-")
            else ""
        )
        num_str = val_match.group(2).lstrip("-")
        gmp_value = float(f"{sign}{num_str}")
    else:
        fallback_match = re.search(
            r"(?:GMP\s*)?(-?\d+(?:\.\d+)?)", cleaned, flags=re.IGNORECASE
        )
        if fallback_match:
            gmp_value = float(fallback_match.group(1))

    pct_match = re.search(r"\(\s*([-+]?\d+(?:\.\d+)?)\s*%\s*\)", cleaned)
    if pct_match:
        gmp_pct = float(pct_match.group(1))
    elif not math.isnan(gmp_value) and issue_price and issue_price > 0:
        gmp_pct = round((gmp_value / issue_price) * 100, 2)

    return gmp_value, gmp_pct


def parse_ipo360_data(ipo360_html: str) -> pd.DataFrame:
    """Parses Mainboard GMP (₹), GMP (%), and Issue Size from ipo360.in's IPO Calendar table."""
    cols_out = ["IPO", "GMP", "GMP Percentage", "Issue Size"]
    if not ipo360_html:
        return pd.DataFrame(columns=cols_out)

    soup = BeautifulSoup(ipo360_html, "html.parser")
    target_table = None

    for table in soup.find_all("table"):
        header_el = table.find("thead") or table.find("tr")
        if not header_el:
            continue
        hdr_text = header_el.get_text(" ", strip=True).upper()
        if "GMP" in hdr_text and ("COMPANY" in hdr_text or "NAME" in hdr_text):
            target_table = table
            break

    if not target_table:
        print("DEBUG: Could not locate IPO Calendar table on ipo360.in.")
        return pd.DataFrame(columns=cols_out)

    thead = target_table.find("thead")
    if thead:
        header_cols = [
            th.get_text(" ", strip=True).lower()
            for th in thead.find_all(["th", "td"])
        ]
    else:
        first_row = target_table.find("tr")
        header_cols = [
            th.get_text(" ", strip=True).lower()
            for th in first_row.find_all(["th", "td"])
        ]

    company_idx = next(
        (
            i
            for i, h in enumerate(header_cols)
            if "company" in h or "name" in h or "ipo" in h
        ),
        0,
    )
    gmp_idx = next(
        (i for i, h in enumerate(header_cols) if "gmp" in h and "%" not in h),
        -1,
    )
    gmp_pct_idx = next(
        (i for i, h in enumerate(header_cols) if "gmp" in h and "%" in h),
        -1,
    )
    size_idx = next(
        (i for i, h in enumerate(header_cols) if "size" in h),
        -1,
    )

    if gmp_idx == -1:
        print(f"DEBUG: Missing GMP header on ipo360.in: {header_cols}")
        return pd.DataFrame(columns=cols_out)

    rows = (
        target_table.find("tbody").find_all("tr")
        if target_table.find("tbody")
        else target_table.find_all("tr")[1:]
    )

    data = []
    for row in rows:
        cols = row.find_all(["td", "th"])
        if len(cols) <= max(company_idx, gmp_idx):
            continue

        company_cell = cols[company_idx]
        cell_upper = company_cell.get_text(" ", strip=True).upper()
        has_sme = bool(re.search(r"\bSME\b", cell_upper))
        has_mainboard = "MAINBOARD" in cell_upper or bool(
            re.search(r"\bMB\b", cell_upper)
        )

        # Skip SME rows when Mainboard tag is absent
        if has_sme and not has_mainboard:
            continue

        ipo_name = _extract_ipo360_company_name(company_cell)
        if not ipo_name:
            continue

        raw_gmp = cols[gmp_idx].get_text(" ", strip=True)
        raw_gmp_pct = (
            cols[gmp_pct_idx].get_text(" ", strip=True)
            if gmp_pct_idx != -1 and gmp_pct_idx < len(cols)
            else ""
        )
        combined = f"{raw_gmp} ({raw_gmp_pct})" if raw_gmp_pct else raw_gmp
        gmp_val, gmp_pct = extract_gmp_data(combined, 0.0)

        raw_size = (
            cols[size_idx].get_text(" ", strip=True)
            if size_idx != -1 and size_idx < len(cols)
            else ""
        )
        issue_size = _clean_size_string(raw_size)

        data.append(
            {
                "IPO": ipo_name,
                "GMP": gmp_val,
                "GMP Percentage": gmp_pct,
                "Issue Size": issue_size,
            }
        )

    return pd.DataFrame(data) if data else pd.DataFrame(columns=cols_out)


def parse_investorgain_subscription_data(sub_html: str) -> pd.DataFrame:
    """Parses QIB and Retail (RII) subscription metrics from InvestorGain."""
    cols_out = ["IPO", "QIB (x)", "Retail (x)"]
    if not sub_html:
        return pd.DataFrame(columns=cols_out)

    soup = BeautifulSoup(sub_html, "html.parser")
    target_table = None

    for table in soup.find_all("table"):
        text_upper = table.get_text(" ").upper()
        if "QIB" in text_upper and (
            "RII" in text_upper or "RETAIL" in text_upper
        ):
            target_table = table
            break

    if not target_table:
        print("DEBUG: Could not locate InvestorGain subscription table.")
        return pd.DataFrame(columns=cols_out)

    thead = target_table.find("thead")
    if thead:
        header_cols = [
            th.get_text(" ", strip=True).lower()
            for th in thead.find_all(["th", "td"])
        ]
    else:
        first_row = target_table.find("tr")
        header_cols = [
            th.get_text(" ", strip=True).lower()
            for th in first_row.find_all(["th", "td"])
        ]

    ipo_idx = next(
        (
            i
            for i, h in enumerate(header_cols)
            if "name" in h or "ipo" in h or "company" in h
        ),
        0,
    )
    qib_idx = next((i for i, h in enumerate(header_cols) if "qib" in h), -1)
    ret_idx = next(
        (
            i
            for i, h in enumerate(header_cols)
            if "rii" in h or "retail" in h
        ),
        -1,
    )

    if qib_idx == -1 or ret_idx == -1:
        print(
            f"DEBUG: Missing QIB/RII headers in InvestorGain subscription table: {header_cols}"
        )
        return pd.DataFrame(columns=cols_out)

    rows = (
        target_table.find("tbody").find_all("tr")
        if target_table.find("tbody")
        else target_table.find_all("tr")[1:]
    )
    data = []

    for row in rows:
        cols = [td.get_text(" ", strip=True) for td in row.find_all(["td", "th"])]
        if len(cols) <= max(ipo_idx, qib_idx, ret_idx):
            continue

        raw_name = cols[ipo_idx]
        if not raw_name or "search" in raw_name.lower():
            continue

        clean_name = re.split(r"\bIPO\b|GMP:", raw_name, flags=re.IGNORECASE)[
            0
        ].strip()
        qib_val = cols[qib_idx].strip() or "N/A"
        ret_val = cols[ret_idx].strip() or "N/A"

        if clean_name:
            data.append(
                {
                    "IPO": clean_name,
                    "QIB (x)": qib_val,
                    "Retail (x)": ret_val,
                }
            )

    return pd.DataFrame(data) if data else pd.DataFrame(columns=cols_out)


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


def parse_ipo_date(
    date_str: str, default_year: Optional[int] = None
) -> Optional[datetime.date]:
    if (
        not date_str
        or not isinstance(date_str, str)
        or date_str.strip() in ["", "--", "-"]
    ):
        return None
    date_clean = clean_date_string(date_str)
    match = re.search(
        r"(\d{1,2})[-/\s]([A-Za-z]{3}|\d{1,2})(?:[-/\s](\d{2,4}))?", date_clean
    )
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
        "jan": 1,
        "feb": 2,
        "mar": 3,
        "apr": 4,
        "may": 5,
        "jun": 6,
        "jul": 7,
        "aug": 8,
        "sep": 9,
        "oct": 10,
        "nov": 11,
        "dec": 12,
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


def is_ipo_currently_open(
    open_date_str: str,
    close_date_str: str,
    target_date: Optional[datetime.date] = None,
) -> bool:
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


def get_ipo_data() -> pd.DataFrame:
    """Scrapes InvestorGain (IPO list, QIB/RII, subscription, dates) and merges GMP & Issue Size from ipo360.in."""
    ig_main_html, ig_sub_html, ipo360_html = fetch_all_pages()

    soup = BeautifulSoup(ig_main_html, "html.parser")
    tables = soup.find_all("table")
    target_table = None

    for table in tables:
        table_text = table.get_text(separator=" ").upper()
        if (
            "NAME" in table_text
            and "PRICE" in table_text
            and (
                "OPEN" in table_text
                or "LISTING" in table_text
                or "GMP" in table_text
            )
        ):
            target_table = table
            break

    if not target_table:
        raise ValueError("Could not locate the IPO table on InvestorGain.")

    headers = target_table.find("thead")
    if headers:
        header_cols = [
            th.get_text(" ", strip=True).lower()
            for th in headers.find_all(["th", "td"])
        ]
    else:
        first_row = target_table.find("tr")
        header_cols = [
            th.get_text(" ", strip=True).lower()
            for th in first_row.find_all(["th", "td"])
        ]

    col_map = {
        "ipo": next(
            (i for i, h in enumerate(header_cols) if "name" in h or "ipo" in h),
            0,
        ),
        "gmp": next(
            (
                i
                for i, h in enumerate(header_cols)
                if "gmp" in h and "updated" not in h
            ),
            -1,
        ),
        "sub": next((i for i, h in enumerate(header_cols) if "sub" in h), -1),
        "price": next(
            (i for i, h in enumerate(header_cols) if "price" in h), -1
        ),
        "size": next(
            (i for i, h in enumerate(header_cols) if "size" in h), -1
        ),
        "open": next((i for i, h in enumerate(header_cols) if "open" in h), -1),
        "close": next(
            (i for i, h in enumerate(header_cols) if "close" in h), -1
        ),
        "listing": next(
            (i for i, h in enumerate(header_cols) if "listing" in h), -1
        ),
    }

    rows = (
        target_table.find("tbody").find_all("tr")
        if target_table.find("tbody")
        else target_table.find_all("tr")[1:]
    )
    parsed_data: List[Dict[str, Any]] = []

    for row in rows:
        cols = row.find_all("td")
        if len(cols) < 5:
            continue

        def get_col_text(idx: int) -> str:
            return (
                cols[idx].get_text(" ", strip=True)
                if 0 <= idx < len(cols)
                else "-"
            )

        raw_name = get_col_text(col_map["ipo"])
        if " SME" in raw_name.upper():
            continue

        clean_name = re.split(r"\bIPO\b", raw_name, flags=re.IGNORECASE)[
            0
        ].strip()
        issue_price = extract_price(get_col_text(col_map["price"]))
        raw_ig_gmp = (
            get_col_text(col_map["gmp"]) if col_map["gmp"] != -1 else "-"
        )
        gmp_value, gmp_pct = extract_gmp_data(raw_ig_gmp, issue_price)
        ig_size = _clean_size_string(
            get_col_text(col_map["size"]) if col_map["size"] != -1 else ""
        )

        parsed_data.append(
            {
                "IPO Name": clean_name,
                "Issue Price": issue_price,
                "GMP": gmp_value,
                "GMP Percentage": gmp_pct,
                "Subscription": get_col_text(col_map["sub"]),
                "Open Date": clean_date_string(get_col_text(col_map["open"])),
                "Close Date": clean_date_string(get_col_text(col_map["close"])),
                "Listing Date": clean_date_string(
                    get_col_text(col_map["listing"])
                ),
                "Issue Size": ig_size,
            }
        )

    main_df = pd.DataFrame(parsed_data)
    if main_df.empty:
        return main_df

    # Merge GMP, GMP Percentage, and Issue Size from ipo360.in
    ipo360_df = parse_ipo360_data(ipo360_html)
    if not ipo360_df.empty:
        ipo360_names = ipo360_df["IPO"].astype(str).tolist()
        for idx, row in main_df.iterrows():
            matched_name = _match_ipo_name(str(row["IPO Name"]), ipo360_names)
            if matched_name:
                match_row = ipo360_df[ipo360_df["IPO"] == matched_name].iloc[0]
                ext_gmp = match_row["GMP"]
                ext_pct = match_row["GMP Percentage"]
                ext_size = match_row["Issue Size"]

                if pd.notna(ext_gmp):
                    main_df.at[idx, "GMP"] = float(ext_gmp)
                    if row["Issue Price"] and row["Issue Price"] > 0:
                        main_df.at[idx, "GMP Percentage"] = round(
                            (float(ext_gmp) / float(row["Issue Price"])) * 100,
                            2,
                        )
                    elif pd.notna(ext_pct):
                        main_df.at[idx, "GMP Percentage"] = float(ext_pct)
                elif pd.notna(ext_pct):
                    main_df.at[idx, "GMP Percentage"] = float(ext_pct)

                if ext_size and ext_size != "N/A":
                    main_df.at[idx, "Issue Size"] = ext_size

    # Merge QIB and Retail (RII) data from InvestorGain Subscription page
    sub_df = parse_investorgain_subscription_data(ig_sub_html)
    qib_list: List[str] = []
    retail_list: List[str] = []

    if not sub_df.empty:
        sub_ipos = sub_df["IPO"].astype(str).tolist()
        for ipo_name in main_df["IPO Name"]:
            matched_name = _match_ipo_name(str(ipo_name), sub_ipos)
            if matched_name:
                match_row = sub_df[sub_df["IPO"] == matched_name].iloc[0]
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
        "IPO Name",
        "Issue Price",
        "GMP",
        "GMP Percentage",
        "QIB (x)",
        "Retail (x)",
        "Subscription",
        "Open Date",
        "Close Date",
        "Listing Date",
        "Issue Size",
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

    gmp_pct_numeric = pd.to_numeric(
        filtered_df["GMP Percentage"], errors="coerce"
    )
    if threshold > 0.0:
        filtered_df = filtered_df[gmp_pct_numeric >= threshold]

    filtered_df = filtered_df.sort_values(
        by="GMP Percentage", ascending=False, na_position="last"
    ).reset_index(drop=True)

    return filtered_df