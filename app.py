"""
Streamlit user interface for the Mainboard IPO GMP Screener
with Gemini IPO Research Assistant workflow.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from config import GMP_THRESHOLD_DEFAULT
from scraper import filter_ipos, get_ipo_data

# ----------------- PAGE CONFIG -----------------
st.set_page_config(
    page_title="Mainboard IPO GMP Screener & Gemini Assistant",
    page_icon="📈",
    layout="wide",
)

# ----------------- SESSION STATE INITIALIZATION -----------------
if "raw_df" not in st.session_state:
    st.session_state["raw_df"] = pd.DataFrame()
if "last_scraped_time" not in st.session_state:
    st.session_state["last_scraped_time"] = None


# ----------------- HELPER FUNCTIONS -----------------
def same_tab_redirect_button(
    label: str, url: str = "https://gemini.google.com/"
) -> None:
    """Renders a custom HTML button that attempts to navigate in the same browser window/tab."""
    st.markdown(
        f"""
        <a href="{url}" target="_top" style="text-decoration:none;">
            <button style="
                background-color:#ff4b4b;
                color:white;
                border:none;
                padding:0.75rem 1.25rem;
                border-radius:0.5rem;
                font-size:1rem;
                font-weight:600;
                cursor:pointer;
                width:100%;
                transition: background-color 0.2s ease;
            " onmouseover="this.style.backgroundColor='#d93838'" onmouseout="this.style.backgroundColor='#ff4b4b'">
                {label}
            </button>
        </a>
        """,
        unsafe_allow_html=True,
    )


def render_clipboard_copy_component(text_to_copy: str) -> None:
    """Renders an optional lightweight JavaScript clipboard copy button."""
    escaped_text = (
        text_to_copy.replace("\\", "\\\\")
        .replace("`", "\\`")
        .replace("$", "\\$")
        .replace('"', '\\"')
    )
    copy_html = f"""
    <div style="margin-top: 5px; margin-bottom: 10px;">
        <button id="copy-btn" onclick="copyPrompt()" style="
            background-color: #2e7d32;
            color: white;
            border: none;
            padding: 0.5rem 1rem;
            border-radius: 0.35rem;
            font-size: 0.9rem;
            font-weight: 600;
            cursor: pointer;
            width: 100%;
        ">
            📋 One-Click Copy Prompt to Clipboard
        </button>
        <span id="copy-status" style="font-size:0.85rem; color:#2e7d32; display:none; margin-left: 8px; font-weight:500;">
            ✅ Copied to clipboard!
        </span>
    </div>
    <script>
    function copyPrompt() {{
        const text = `{escaped_text}`;
        navigator.clipboard.writeText(text).then(() => {{
            const status = document.getElementById('copy-status');
            const btn = document.getElementById('copy-btn');
            btn.innerText = '✅ Copied!';
            status.style.display = 'inline';
            setTimeout(() => {{
                btn.innerText = '📋 One-Click Copy Prompt to Clipboard';
                status.style.display = 'none';
            }}, 3000);
        }}).catch(err => {{
            console.error('Failed to copy: ', err);
            alert('Could not copy automatically. Please select the text area and press Ctrl+C / Cmd+C.');
        }});
    }}
    </script>
    """
    components.html(copy_html, height=55)


def get_ipo_name_column(df: pd.DataFrame) -> Optional[str]:
    """Identifies the IPO name column across different possible variations."""
    if df.empty:
        return None
    for col in df.columns:
        col_lower = str(col).strip().lower()
        if "name" in col_lower or "ipo" in col_lower or "company" in col_lower:
            return col
    return df.columns[0]


def format_ipo_rows_for_prompt(df: pd.DataFrame) -> str:
    """Formats DataFrame rows into a clean, markdown-style structured text block for prompts."""
    if df.empty:
        return "No specific IPO data available. Please evaluate the user-specified IPOs based on latest public filings."

    ipo_name_col = get_ipo_name_column(df) or "IPO Name"
    lines = []

    for idx, row in df.iterrows():
        name = str(row.get(ipo_name_col, "Unknown IPO")).strip()
        issue_price = row.get("Issue Price", "TBA")
        gmp = row.get("GMP", "N/A")
        gmp_pct = row.get("GMP Percentage", "N/A")
        subscription = row.get("Subscription", "N/A")
        open_date = row.get("Open Date", "TBA")
        close_date = row.get("Close Date", "TBA")
        listing_date = row.get("Listing Date", "TBA")
        updated_on = row.get("Updated On", "N/A")

        price_str = (
            f"₹{issue_price:,.2f}"
            if isinstance(issue_price, (int, float)) and issue_price > 0
            else str(issue_price)
        )
        gmp_str = (
            f"₹{gmp:,.2f}"
            if isinstance(gmp, (int, float))
            else str(gmp)
        )
        gmp_pct_str = (
            f"{gmp_pct:.2f}%"
            if isinstance(gmp_pct, (int, float))
            else str(gmp_pct)
        )

        block = (
            f"- **{name}**\n"
            f"  - Issue Price: {price_str}\n"
            f"  - Current GMP: {gmp_str} ({gmp_pct_str})\n"
            f"  - Subscription Status: {subscription}\n"
            f"  - Timeline: Open: {open_date} | Close: {close_date} | Expected Listing: {listing_date}\n"
            f"  - GMP Last Updated: {updated_on}"
        )
        lines.append(block)

    return "\n\n".join(lines)


def build_shortlist_prompt(df: pd.DataFrame, threshold: float) -> str:
    """Prompt 1: Mainboard IPO Shortlist Prompt."""
    formatted_data = format_ipo_rows_for_prompt(df)
    return f"""Act as an IPO research analyst. Use the latest publicly available information from reliable sources such as company RHP/DRHP, stock exchange filings, registrar updates, financial news, and credible IPO tracking websites.

I have screened the following Mainboard IPOs using a GMP threshold of {threshold}%:

{formatted_data}

Please analyze these IPOs and create a ranked shortlist for short-term listing gain potential.

Analyze:
1. GMP percentage
2. Issue price
3. Subscription status
4. Business model
5. Industry
6. Listing expectations
7. Demand indicators
8. Risk factors
9. Final ranking for listing gain

Important:
- GMP is unofficial and changes frequently.
- GMP should not be treated as guaranteed listing gain.
- Use latest public information.
- Mention source links wherever possible.
- If data is unavailable, clearly say unavailable instead of assuming."""


def build_fundamental_prompt(df: pd.DataFrame, threshold: float) -> str:
    """Prompt 2: Detailed IPO Fundamental Analysis Prompt."""
    formatted_data = format_ipo_rows_for_prompt(df)
    return f"""Act as a fundamental IPO research analyst. Use the latest publicly available information from reliable sources including RHP/DRHP, stock exchange filings, company website, financial media, and IPO tracking platforms.

I have shortlisted these Mainboard IPOs using a GMP threshold of {threshold}%:

{formatted_data}

For each IPO, analyze:

1. Company overview
2. Industry and sector
3. Products or services
4. Revenue for the last 3 financial years
5. Year on year revenue growth
6. EBITDA for the last 3 financial years
7. EBITDA margin trend
8. PAT or net profit trend
9. PAT margin trend
10. Debt position
11. Cash flow quality
12. Listed peers or industry benchmarks
13. Comparison with industry valuation
14. Strengths
15. Weaknesses
16. Opportunities
17. Risks
18. Valuation comfort
19. Whether the IPO looks suitable for listing gain, medium-term holding, or should be avoided

Important:
- Mention source links wherever possible.
- If data is unavailable, clearly say unavailable.
- Do not assume financial numbers.
- Give a balanced view."""


def build_red_flag_prompt(df: pd.DataFrame, threshold: float) -> str:
    """Prompt 3: IPO Red Flag Check Prompt."""
    formatted_data = format_ipo_rows_for_prompt(df)
    return f"""Act as a cautious IPO risk analyst. Use the latest public information and check red flags for the following Mainboard IPOs:

{formatted_data}

Check the following risk areas:

1. High valuation
2. Falling revenue growth
3. Falling EBITDA margin
4. Weak profitability
5. High debt
6. Low or weak subscription demand
7. Aggressive IPO pricing
8. Promoter/legal issues
9. Related party transactions
10. Dependency on few customers
11. Dependency on few suppliers
12. Weak industry outlook
13. Recent regulatory issues
14. Unusual GMP movement
15. Any concern from RHP/DRHP

Conclude with:
- Red flag severity: Low, Medium, or High
- Whether the IPO is suitable for listing gain only
- Whether the IPO is suitable for medium-term holding
- Whether the IPO should be avoided"""


def build_custom_prompt(
    df: pd.DataFrame,
    selected_ipos: List[str],
    custom_question: str,
    threshold: float,
) -> str:
    """Prompt 4: Custom Question Prompt."""
    formatted_data = format_ipo_rows_for_prompt(df)
    question = (
        custom_question.strip()
        if custom_question.strip()
        else "Evaluate the fundamentals, risks, and listing gain prospects for the selected IPOs."
    )
    return f"""Act as an IPO research analyst. Use latest publicly available information and cite sources wherever possible.

Selected Mainboard IPOs (screened with GMP threshold of {threshold}%):

{formatted_data}

User question:
{question}

Please answer the user question specifically for the selected IPOs. If required, compare the IPOs and provide a practical conclusion. Do not assume missing data. Clearly say unavailable if reliable information is not found."""


# ----------------- UI / SIDEBAR -----------------
st.sidebar.title("⚙️ Configuration")

threshold_input = st.sidebar.number_input(
    "GMP Threshold %",
    min_value=0.0,
    max_value=500.0,
    value=float(GMP_THRESHOLD_DEFAULT),
    step=1.0,
    help="Filter to show only IPOs with a GMP % strictly greater than this value.",
)

st.sidebar.markdown("---")
st.sidebar.info(
    "💡 **Workflow:**\n\n"
    "1. Click **Run Screener** to fetch live Mainboard IPOs.\n"
    "2. View screener results in **Tab 1**.\n"
    "3. Switch to **Gemini IPO Research Assistant (Tab 2)** to generate prompts and analyze directly in Gemini."
)

# ----------------- HEADER & TABS -----------------
st.title("📈 Mainboard IPO Screener & Research Hub")
st.markdown(
    "Live Grey Market Premium (GMP) tracking combined with structured, AI-ready prompt generation for in-depth Google Gemini research."
)

tab1, tab2, tab3 = st.tabs(
    [
        "📊 Screener Results",
        "🤖 Gemini IPO Research Assistant",
        "📖 How to Use",
    ]
)

# ----------------- TAB 1: SCREENER RESULTS -----------------
with tab1:
    col_btn, col_info = st.columns([1, 2])
    with col_btn:
        run_screener = st.button(
            "🚀 Run Screener", type="primary", use_container_width=True
        )

    if run_screener:
        with st.spinner(
            "Firing up headless browser to bypass protections. This may take 5-10 seconds..."
        ):
            try:
                raw_df = get_ipo_data()
                st.session_state["raw_df"] = raw_df
                st.session_state["last_scraped_time"] = datetime.now()
                st.success("✅ Scraped live IPO data successfully!")
            except ConnectionError as e:
                st.error(f"🌐 **Network Error:** {e}")
                st.info(
                    "The connection timed out or Cloudflare blocked the browser."
                )
            except ValueError as e:
                st.error(f"❌ **Data Parsing Error:** {str(e)}")
            except Exception as e:
                st.error(f"⚠️ **Unexpected Error:** {str(e)}")

    # Process and show data from session state
    if not st.session_state["raw_df"].empty:
        raw_df = st.session_state["raw_df"]
        filtered_df = filter_ipos(raw_df, threshold_input)

        if st.session_state["last_scraped_time"]:
            st.caption(
                f"🕒 Last updated: {st.session_state['last_scraped_time'].strftime('%d %b %Y, %I:%M:%S %p')}"
            )

        # Metrics Calculation
        total_found = len(raw_df)
        total_above_threshold = len(filtered_df)
        highest_gmp = (
            f"{filtered_df['GMP Percentage'].iloc[0]:.2f}%"
            if not filtered_df.empty
            else "N/A"
        )

        # Summary Cards
        st.markdown("### 📊 Summary Metrics")
        m_col1, m_col2, m_col3 = st.columns(3)
        m_col1.metric("Total Mainboard IPOs Found", total_found)
        m_col2.metric(
            f"IPOs Above {threshold_input}% Threshold", total_above_threshold
        )
        m_col3.metric("Highest GMP %", highest_gmp)

        # Results Table
        st.markdown(f"### 📋 Top Mainboard IPOs (> {threshold_input}%)")

        if filtered_df.empty:
            st.warning(
                f"No active Mainboard IPOs found with a GMP higher than {threshold_input}%."
            )
        else:
            display_df = filtered_df.copy()
            display_df["Issue Price"] = display_df["Issue Price"].apply(
                lambda x: f"₹{x:,.2f}"
                if isinstance(x, (int, float)) and x > 0
                else "TBA"
            )
            display_df["GMP"] = display_df["GMP"].apply(
                lambda x: f"₹{x:,.2f}"
                if isinstance(x, (int, float))
                else str(x)
            )
            display_df["GMP Percentage"] = display_df["GMP Percentage"].apply(
                lambda x: f"{x:.2f}%"
                if isinstance(x, (int, float))
                else str(x)
            )

            st.dataframe(display_df, use_container_width=True, hide_index=True)

            csv = filtered_df.to_csv(index=False).encode("utf-8")
            st.download_button(
                label="💾 Download Results CSV",
                data=csv,
                file_name=f"Mainboard_IPO_Screener_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
                mime="text/csv",
            )
    else:
        st.info(
            "👈 Set your threshold on the left and click **'Run Screener'** to fetch live data."
        )


# ----------------- TAB 2: GEMINI IPO RESEARCH ASSISTANT -----------------
with tab2:
    st.header("🤖 Gemini IPO Research Assistant")

    st.info(
        "💡 **How this works:** This section does not use any Gemini API or API key. "
        "It generates structured, research-grade prompts from your screened IPO data. "
        "Click **Open Gemini in Same Tab** (or the New Tab fallback), log in to Gemini with your Google account, "
        "paste the generated prompt, and let Gemini analyze live RHP filings and market data."
    )

    # Resolve active dataframe
    active_df = (
        st.session_state["raw_df"]
        if not st.session_state["raw_df"].empty
        else pd.DataFrame()
    )
    filtered_active_df = (
        filter_ipos(active_df, threshold_input)
        if not active_df.empty
        else pd.DataFrame()
    )

    ipo_name_col = get_ipo_name_column(filtered_active_df)

    # 1. IPO Selection Logic
    st.subheader("1️⃣ Select IPOs for Research")

    available_ipos = []
    if not filtered_active_df.empty and ipo_name_col:
        available_ipos = (
            filtered_active_df[ipo_name_col].dropna().unique().tolist()
        )

    selected_ipos = []
    manual_ipos = ""

    if available_ipos:
        selected_ipos = st.multiselect(
            "Select IPOs to include in the research prompt:",
            options=available_ipos,
            default=available_ipos,
            help="By default, all IPOs matching your GMP threshold are selected.",
        )
    else:
        st.warning(
            f"No IPOs are currently above the selected GMP threshold ({threshold_input}%) or screener has not run yet. "
            "You can still type IPO names manually below."
        )

    manual_ipos = st.text_input(
        "Optional: Add/Enter manual IPO names (comma-separated):",
        placeholder="e.g. Acme Corp IPO, Nova Tech IPO",
        help="Use this to evaluate upcoming IPOs not present in the current screener list.",
    )

    # Filter dataframe to user selection
    if not filtered_active_df.empty and ipo_name_col and selected_ipos:
        prompt_df = filtered_active_df[
            filtered_active_df[ipo_name_col].isin(selected_ipos)
        ].copy()
    else:
        prompt_df = pd.DataFrame()

    # Append manual IPO rows if provided
    if manual_ipos.strip():
        extra_names = [
            name.strip()
            for name in manual_ipos.split(",")
            if name.strip()
        ]
        extra_rows = [
            {
                (ipo_name_col or "IPO Name"): name,
                "Issue Price": "Refer latest RHP",
                "GMP": "Refer grey market",
                "GMP Percentage": "N/A",
                "Subscription": "Refer exchange updates",
                "Open Date": "TBA",
                "Close Date": "TBA",
                "Listing Date": "TBA",
                "Updated On": "Manual Entry",
            }
            for name in extra_names
        ]
        if prompt_df.empty:
            prompt_df = pd.DataFrame(extra_rows)
        else:
            prompt_df = pd.concat(
                [prompt_df, pd.DataFrame(extra_rows)], ignore_index=True
            )

    st.markdown("---")

    # 2. Prompt Type Selection
    st.subheader("2️⃣ Choose Analysis Type")
    prompt_type = st.radio(
        "Select the prompt template to generate:",
        options=[
            "Mainboard IPO Shortlist",
            "Detailed Fundamental Analysis",
            "Red Flag Check",
            "Custom Question",
        ],
        horizontal=True,
    )

    custom_question = ""
    if prompt_type == "Custom Question":
        custom_question = st.text_area(
            "Enter your specific question or evaluation criteria:",
            placeholder="e.g., Compare the working capital cycle and promoter holding dilution for these IPOs.",
            height=100,
        )

    # 3. Generate Prompt Content
    if prompt_type == "Mainboard IPO Shortlist":
        generated_prompt = build_shortlist_prompt(prompt_df, threshold_input)
    elif prompt_type == "Detailed Fundamental Analysis":
        generated_prompt = build_fundamental_prompt(prompt_df, threshold_input)
    elif prompt_type == "Red Flag Check":
        generated_prompt = build_red_flag_prompt(prompt_df, threshold_input)
    else:
        generated_prompt = build_custom_prompt(
            prompt_df, selected_ipos, custom_question, threshold_input
        )

    st.markdown("---")

    # 4. Prompt Display & Clipboard Actions
    st.subheader("3️⃣ Generated Gemini Prompt")
    st.text_area(
        "Copy this prompt directly into Google Gemini:",
        value=generated_prompt,
        height=380,
        help="Click inside the box and press Ctrl+A, Ctrl+C (or Cmd+A, Cmd+C) to copy.",
    )

    # Copy Button + Download Button in columns
    action_col1, action_col2 = st.columns([1, 1])
    with action_col1:
        render_clipboard_copy_component(generated_prompt)
    with action_col2:
        st.download_button(
            label="💾 Download Prompt (.txt)",
            data=generated_prompt,
            file_name=f"Gemini_IPO_Prompt_{prompt_type.replace(' ', '_')}_{datetime.now().strftime('%Y%m%d_%H%M')}.txt",
            mime="text/plain",
            use_container_width=True,
        )

    st.markdown("---")

    # 5. Redirect Section
    st.subheader("4️⃣ Open Google Gemini")
    st.caption(
        "⚠️ *Note: Same-tab redirection depends on your browser and host iframe policies. If the primary button does not open in the same tab, use the new-tab fallback button.*"
    )

    redir_col1, redir_col2 = st.columns(2)
    with redir_col1:
        same_tab_redirect_button(
            "🚀 Open Gemini in Same Tab", "https://gemini.google.com/"
        )
    with redir_col2:
        st.link_button(
            "🌐 Open Gemini in New Tab",
            "https://gemini.google.com/",
            use_container_width=True,
        )


# ----------------- TAB 3: HOW TO USE -----------------
with tab3:
    st.header("📖 How to Use the Screener & Gemini Workflow")

    st.markdown(
        """
    Follow this simple step-by-step workflow to identify high-demand IPOs and conduct institutional-grade analysis using Google Gemini:

    ---

    ### 📌 Step-by-Step Guide

    1. **Run the Screener:**
       - Adjust the **GMP Threshold %** in the left sidebar (e.g., `20%` or `30%`).
       - Click **🚀 Run Screener** in **Tab 1** to scrape live Mainboard IPO GMP and subscription data.

    2. **Review Filtered IPOs:**
       - Review the summary metrics (Total found, Above threshold, Highest GMP) and the filtered table.
       - Download the filtered CSV if you want a local backup.

    3. **Switch to Gemini Assistant:**
       - Click on the **🤖 Gemini IPO Research Assistant** tab (Tab 2).

    4. **Select IPOs for Research:**
       - Use the multiselect dropdown to pick the specific IPOs you want to analyze.
       - If an IPO is missing or not yet in the active table, add its name in the manual entry input.

    5. **Choose Your Prompt Template:**
       - **Mainboard IPO Shortlist:** Ranks IPOs based on demand, subscription, and listing gain suitability.
       - **Detailed Fundamental Analysis:** Comprehensive 19-point check covering 3-year revenue, EBITDA, PAT, debt, valuation, and peer comparisons.
       - **Red Flag Check:** Detects aggressive pricing, falling margins, litigation, customer concentration, and RHP risks.
       - **Custom Question:** Ask Gemini your own tailored question regarding the shortlisted IPOs.

    6. **Copy or Download the Prompt:**
       - Click the green **📋 One-Click Copy Prompt** button (or manually select and copy from the text box).
       - Or click **💾 Download Prompt (.txt)** to save it for later.

    7. **Open Google Gemini:**
       - Click **🚀 Open Gemini in Same Tab** to navigate in your current window.
       - If your browser prevents same-tab top-frame redirection, click **🌐 Open Gemini in New Tab**.

    8. **Paste and Analyze in Gemini:**
       - Log into [gemini.google.com](https://gemini.google.com/) using your Google account.
       - Paste the prompt into Gemini and press enter.
       - Gemini will fetch the latest RHP filings, live financial news, and peer valuations directly.
    """
    )





# import os
# import datetime
# import streamlit as st
# import pandas as pd

# # Import scraping and filtering functions from scrapper.py
# from scraper import get_ipo_data, filter_ipos

# # Optional: Google GenAI SDK for direct in-app generation
# try:
#     from google import genai
#     GENAI_AVAILABLE = True
# except ImportError:
#     try:
#         import google.generativeai as genai_legacy
#         GENAI_AVAILABLE = "legacy"
#     except ImportError:
#         GENAI_AVAILABLE = False

# # --- PAGE CONFIGURATION ---
# st.set_page_config(
#     page_title="Mainboard IPO GMP Tracker & Analyst",
#     page_icon="📈",
#     layout="wide"
# )

# # --- CACHED SCRAPER FUNCTION ---
# @st.cache_data(ttl=600, show_spinner=False)
# def load_scraped_data():
#     """Scrapes and caches IPO data for 10 minutes to prevent rate limiting."""
#     return get_ipo_data()


# def generate_gemini_prompt(df: pd.DataFrame) -> str:
#     """Formats the filtered IPO dataframe into a structured analyst prompt."""
#     if df.empty:
#         return "No currently open Mainboard IPOs found for today."

#     ipo_list_str = ""
#     for _, row in df.iterrows():
#         ipo_list_str += (
#             f"- **{row['IPO Name']}**\n"
#             f"  - Issue Price: ₹{row['Issue Price']:.2f}\n"
#             f"  - Current GMP: ₹{row['GMP']:.2f} ({row['GMP Percentage']:.2f}%)\n"
#             f"  - Subscription Status: {row['Subscription']}\n"
#             f"  - Timeline: Open: {row['Open Date']} | Close: {row['Close Date']} | Expected Listing: {row['Listing Date']}\n"
#             f"  - GMP Last Updated: {row['Updated On']}\n\n"
#         )

#     prompt = f"""Act as an IPO research analyst. Use the latest publicly available information from reliable sources such as company RHP/DRHP, stock exchange filings, registrar updates, and financial news.

# I have screened the following Mainboard IPOs currently OPEN as of today ({datetime.date.today().strftime('%d-%b-%Y')}):

# {ipo_list_str.strip()}

# Please analyze these open IPOs and create a ranked shortlist for short-term listing gain potential.

# Analyze:
# 1. GMP percentage vs Issue Price
# 2. Subscription status & Demand indicators
# 3. Business model & Industry risks
# 4. Expected listing performance
# 5. Final ranking recommendation for listing gain

# Important:
# - GMP is unofficial and volatile.
# - Clearly state if any specific data is unavailable.
# - Provide a clear, actionable summary."""
#     return prompt


# def run_gemini_direct_analysis(prompt: str, api_key: str) -> str:
#     """Calls Gemini API directly to generate in-page analysis."""
#     try:
#         if GENAI_AVAILABLE is True:
#             client = genai.Client(api_key=api_key)
#             response = client.models.generate_content(
#                 model='gemini-2.5-flash',
#                 contents=prompt
#             )
#             return response.text
#         elif GENAI_AVAILABLE == "legacy":
#             import google.generativeai as genai_legacy
#             genai_legacy.configure(api_key=api_key)
#             model = genai_legacy.GenerativeModel("gemini-1.5-flash")
#             response = model.generate_content(prompt)
#             return response.text
#         else:
#             return "Google GenAI SDK is not installed. Please run `pip install google-genai`."
#     except Exception as e:
#         return f"Error communicating with Gemini API: {str(e)}"


# # --- STREAMLIT UI ---
# st.title("📈 Mainboard IPO Screener & Live Analyst")
# st.caption(f"Filtering live Mainboard IPOs for Today: **{datetime.date.today().strftime('%d-%b-%Y')}**")

# # --- SIDEBAR CONTROLS ---
# with st.sidebar:
#     st.header("⚙️ Filter Settings")
#     gmp_threshold = st.slider("Min GMP Percentage (%)", min_value=0.0, max_value=100.0, value=15.0, step=1.0)
#     only_open_today = st.checkbox("Show Only IPOs Open Today", value=True, help="Filters by Open Date <= Today <= Close Date")
    
#     st.markdown("---")
#     st.subheader("🔑 Gemini API Settings")
#     api_key_input = st.text_input(
#         "Google Gemini API Key (Optional)",
#         type="password",
#         value=os.environ.get("GEMINI_API_KEY", ""),
#         help="Provide your key to get automatic in-page analysis, or use the instant copy-paste box below."
#     )
    
#     if st.button("🔄 Refresh Data", use_container_width=True):
#         st.cache_data.clear()
#         st.rerun()

# # --- FETCH & FILTER DATA ---
# with st.spinner("Scraping and analyzing live IPO data..."):
#     try:
#         raw_df = load_scraped_data()
#         filtered_df = filter_ipos(raw_df, threshold=gmp_threshold, only_open=only_open_today)
#     except Exception as e:
#         st.error(f"Failed to fetch IPO data: {e}")
#         filtered_df = pd.DataFrame()

# # --- MAIN DASHBOARD ---
# col1, col2, col3 = st.columns(3)
# col1.metric("Total Scraped", len(raw_df) if not raw_df.empty else 0)
# col2.metric("Matching Filters", len(filtered_df))
# col3.metric("Min GMP Filter", f"{gmp_threshold}%")

# st.markdown("### 📋 Screened Mainboard IPOs")

# if filtered_df.empty:
#     st.warning("No Mainboard IPOs match your criteria for today.")
# else:
#     # Display the styled dataframe
#     st.dataframe(
#         filtered_df[[
#             "IPO Name", "Issue Price", "GMP", "GMP Percentage", 
#             "Subscription", "Open Date", "Close Date", "Listing Date", "Updated On"
#         ]],
#         use_container_width=True,
#         hide_index=True
#     )

# st.markdown("---")

# # --- IN-PAGE GEMINI SHORT-PAGE / ANALYZER PANEL ---
# st.subheader("🤖 Google Gemini IPO Research Assistant")

# if filtered_df.empty:
#     st.info("No IPOs available to generate an analysis.")
# else:
#     # Generate the formatted prompt from current data
#     prompt_text = generate_gemini_prompt(filtered_df)

#     tab1, tab2 = st.tabs(["✨ In-Page AI Summary", "📋 Ready-to-Copy Prompt"])

#     with tab1:
#         st.write("Generate a quick research briefing on this page without opening any new tab:")
        
#         if st.button("⚡ Generate Gemini Summary Now", type="primary"):
#             if api_key_input:
#                 with st.spinner("Gemini is evaluating IPO fundamentals, subscriptions, and GMP..."):
#                     ai_response = run_gemini_direct_analysis(prompt_text, api_key_input)
#                     st.markdown("### 📊 In-Page Research Brief")
#                     st.markdown(ai_response)
#             else:
#                 st.info("💡 **Tip:** Enter your Gemini API Key in the left sidebar to generate responses automatically here. Alternatively, grab the prompt in the next tab to paste into your chat.")

#     with tab2:
#         st.write("Copy the structured analyst prompt with one click:")
#         st.code(prompt_text, language="markdown")





# """
# Streamlit user interface for the Mainboard IPO GMP Screener.
# """
# import streamlit as st
# import pandas as pd
# from datetime import datetime

# from config import GMP_THRESHOLD_DEFAULT
# from scraper import get_ipo_data, filter_ipos

# st.set_page_config(
#     page_title="Mainboard IPO GMP Screener",
#     page_icon="📈",
#     layout="wide"
# )

# # ----------------- UI / SIDEBAR -----------------
# st.sidebar.title("⚙️ Configuration")

# threshold_input = st.sidebar.number_input(
#     "GMP Threshold %",
#     min_value=0.0,
#     max_value=500.0,
#     value=float(GMP_THRESHOLD_DEFAULT),
#     step=1.0,
#     help="Filter to show only IPOs with a GMP % strictly greater than this value."
# )

# st.sidebar.markdown("---")
# st.sidebar.info("This application uses a headless browser to safely scrape live Mainboard IPO GMP data when triggered.")

# # ----------------- MAIN AREA -----------------
# st.title("📈 Mainboard IPO GMP Screener")
# st.markdown("Easily extract, filter, and discover highly demanded Mainboard IPOs based on their current Grey Market Premium (GMP).")

# if st.button("🚀 Run Screener", type="primary", use_container_width=True):
#     with st.spinner("Firing up headless browser to bypass protections. This may take 5-10 seconds..."):
#         try:
#             # Scrape, Process, Filter
#             raw_df = get_ipo_data()
#             filtered_df = filter_ipos(raw_df, threshold_input)
            
#             # Metrics Calculation
#             total_found = len(raw_df)
#             total_above_threshold = len(filtered_df)
#             highest_gmp = f"{filtered_df['GMP Percentage'].iloc[0]:.2f}%" if not filtered_df.empty else "N/A"
            
#             # Summary Cards
#             st.markdown("### 📊 Summary Metrics")
#             col1, col2, col3 = st.columns(3)
#             col1.metric("Total Mainboard IPOs Found", total_found)
#             col2.metric(f"IPOs Above {threshold_input}% Threshold", total_above_threshold)
#             col3.metric("Highest GMP %", highest_gmp)
            
#             # Results Table
#             st.markdown(f"### 📋 Top Mainboard IPOs (> {threshold_input}%)")
            
#             if filtered_df.empty:
#                 st.warning(f"No active Mainboard IPOs found with a GMP higher than {threshold_input}%.")
#             else:
#                 # Formatting columns for display
#                 display_df = filtered_df.copy()
                
#                 display_df["Issue Price"] = display_df["Issue Price"].apply(lambda x: f"₹{x:,.2f}" if x > 0 else "TBA")
#                 display_df["GMP"] = display_df["GMP"].apply(lambda x: f"₹{x:,.2f}")
#                 display_df["GMP Percentage"] = display_df["GMP Percentage"].apply(lambda x: f"{x:.2f}%")
                
#                 st.dataframe(display_df, use_container_width=True, hide_index=True)
                
#                 # Download Button
#                 csv = filtered_df.to_csv(index=False).encode('utf-8')
#                 st.download_button(
#                     label="💾 Download Results CSV",
#                     data=csv,
#                     file_name=f"Mainboard_IPO_Screener_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
#                     mime="text/csv"
#                 )

#         except ConnectionError as e:
#             st.error(f"🌐 **Network Error:** {e}")
#             st.info("The connection timed out or Cloudflare blocked the browser.")
#         except ValueError as e:
#             st.error(f"❌ **Data Parsing Error:** {str(e)}")
#         except Exception as e:
#             st.error(f"⚠️ **Unexpected Error:** {str(e)}")
# else:
#     st.info("👈 Set your threshold on the left and click **'Run Screener'** to fetch live data.")