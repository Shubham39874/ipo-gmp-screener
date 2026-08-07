"""
Streamlit user interface for the Mainboard IPO GMP Screener.
"""
import streamlit as st
import pandas as pd
from datetime import datetime

from config import GMP_THRESHOLD_DEFAULT
from scraper import get_ipo_data, filter_ipos

st.set_page_config(
    page_title="Mainboard IPO GMP Screener",
    page_icon="📈",
    layout="wide"
)

# ----------------- UI / SIDEBAR -----------------
st.sidebar.title("⚙️ Configuration")

threshold_input = st.sidebar.number_input(
    "GMP Threshold %",
    min_value=0.0,
    max_value=500.0,
    value=float(GMP_THRESHOLD_DEFAULT),
    step=1.0,
    help="Filter to show only IPOs with a GMP % strictly greater than this value."
)

st.sidebar.markdown("---")
st.sidebar.info("This application uses a headless browser to safely scrape live Mainboard IPO GMP data when triggered.")

# ----------------- MAIN AREA -----------------
st.title("📈 Mainboard IPO GMP Screener")
st.markdown("Easily extract, filter, and discover highly demanded Mainboard IPOs based on their current Grey Market Premium (GMP).")

if st.button("🚀 Run Screener", type="primary", use_container_width=True):
    with st.spinner("Firing up headless browser to bypass protections. This may take 5-10 seconds..."):
        try:
            # Scrape, Process, Filter
            raw_df = get_ipo_data()
            filtered_df = filter_ipos(raw_df, threshold_input)
            
            # Metrics Calculation
            total_found = len(raw_df)
            total_above_threshold = len(filtered_df)
            highest_gmp = f"{filtered_df['GMP Percentage'].iloc[0]:.2f}%" if not filtered_df.empty else "N/A"
            
            # Summary Cards
            st.markdown("### 📊 Summary Metrics")
            col1, col2, col3 = st.columns(3)
            col1.metric("Total Mainboard IPOs Found", total_found)
            col2.metric(f"IPOs Above {threshold_input}% Threshold", total_above_threshold)
            col3.metric("Highest GMP %", highest_gmp)
            
            # Results Table
            st.markdown(f"### 📋 Top Mainboard IPOs (> {threshold_input}%)")
            
            if filtered_df.empty:
                st.warning(f"No active Mainboard IPOs found with a GMP higher than {threshold_input}%.")
            else:
                # Formatting columns for display
                display_df = filtered_df.copy()
                
                display_df["Issue Price"] = display_df["Issue Price"].apply(lambda x: f"₹{x:,.2f}" if x > 0 else "TBA")
                display_df["GMP"] = display_df["GMP"].apply(lambda x: f"₹{x:,.2f}")
                display_df["GMP Percentage"] = display_df["GMP Percentage"].apply(lambda x: f"{x:.2f}%")
                
                st.dataframe(display_df, use_container_width=True, hide_index=True)
                
                # Download Button
                csv = filtered_df.to_csv(index=False).encode('utf-8')
                st.download_button(
                    label="💾 Download Results CSV",
                    data=csv,
                    file_name=f"Mainboard_IPO_Screener_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
                    mime="text/csv"
                )

        except ConnectionError as e:
            st.error(f"🌐 **Network Error:** {e}")
            st.info("The connection timed out or Cloudflare blocked the browser.")
        except ValueError as e:
            st.error(f"❌ **Data Parsing Error:** {str(e)}")
        except Exception as e:
            st.error(f"⚠️ **Unexpected Error:** {str(e)}")
else:
    st.info("👈 Set your threshold on the left and click **'Run Screener'** to fetch live data.")