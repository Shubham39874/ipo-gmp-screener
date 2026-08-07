### `EXPLANATION.md`
```markdown
# Application Documentation

## 1. File Purposes
- **`app.py`**: The Streamlit user interface. It draws buttons, handles user input, catches errors, and renders final charts/tables.
- **`scraper.py`**: Contains the business logic. Handles Selenium setup, waits for Cloudflare bypass, parses HTML, cleans strings, and calculates percentages.
- **`config.py`**: Central storage for hardcoded values. 

## 2. Function Explanations (`scraper.py`)
- **`fetch_html()`**: Uses the `selenium` library to launch an invisible Google Chrome instance. It loads the page and physically waits (`time.sleep(6)`) for Cloudflare to verify the "browser" before extracting the HTML.
- **`extract_price(price_str)`**: Uses Regex to clean text, dropping currency symbols and pulling out just the float value.
- **`extract_gmp_data(gmp_str, issue_price)`**: Splits InvestorGain's complex multi-line strings to cleanly separate the numerical value from the explicit percentage.
- **`get_ipo_data()`**: Connects to `BeautifulSoup` using the HTML provided by Selenium. It finds the `<table>` based on generalized keywords, reads headers dynamically, cleans data, and returns a DataFrame.
- **`filter_ipos(df, threshold)`**: Pandas filter to strip out values lower than the user's input and sort.

## 3. Web Scraping Strategy
Because of Cloudflare, standard GET requests fail. By implementing `webdriver_manager`, the application automatically downloads the correct web driver for your version of Chrome, launches it headlessly (so it doesn't pop up on your screen), acts like a human, grabs the code, and shuts itself down safely.

## 4. Error Handling
- Cloudflare triggers are natively bypassed via Selenium JS execution.
- A manual `ValueError` handles missing tables so the app doesn't crash completely if the CSS structure fails.