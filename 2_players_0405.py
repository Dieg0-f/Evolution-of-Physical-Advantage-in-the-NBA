import time
import pandas as pd
import re
import os
import logging
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager

# ==========================================
# 0. SETUP LOGGING
# ==========================================

LOG_DIR = "scraping/log" 
LOG_FILE = "log_2_players_0405.txt"

# Create directory if it doesn't exist
if not os.path.exists(LOG_DIR):
    os.makedirs(LOG_DIR)

log_path = os.path.join(LOG_DIR, LOG_FILE)

logging.basicConfig(
    filename=log_path,
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%H:%M:%S',
    filemode='w'
)

def log_msg(message):
    """Logs a message to the file and prints it to the console."""
    logging.info(message)
    print(message) 

def log_error(message):
    """Logs an error to the file and prints it to the console with an ERROR prefix."""
    logging.error(message)
    print(f"ERROR: {message}")


# ==========================================
# 1. SCRAPING & PARSING FUNCTIONS
# ==========================================

def get_html_with_selenium(url, driver):
    """
    Downloads HTML content using the provided Selenium driver.
    """
    try:
        log_msg(f"Navigating to: {url}")
        driver.get(url)
        time.sleep(5) # Wait for page load
        # Scroll down to trigger lazy loading if necessary
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight/2);")
        time.sleep(2)
        html = driver.page_source
        return html
    except Exception as e:
        log_error(f"Selenium error while loading {url}: {e}")
        return None

def parse_stats(html_content):
    """
    Parses the main per-game stats table from the HTML.
    """
    if not html_content:
        return pd.DataFrame()

    soup = BeautifulSoup(html_content, 'html.parser')
    table = soup.find('table', {'id': 'per_game_stats'})
    
    if not table:
        log_error("'per_game_stats' table not found in HTML.")
        return pd.DataFrame()

    rows = table.find('tbody').find_all('tr')
    players_data = []

    for row in rows:
        # Skip header rows that repeat in the table
        if row.get('class') and 'thead' in row.get('class'):
            continue

        player_dict = {}
        
        # --- Extract Name and ID ---
        # Basketball-reference sometimes uses 'player' or 'name_display'
        name_cell = row.find('td', {'data-stat': 'player'}) or row.find('td', {'data-stat': 'name_display'})
        
        if name_cell:
            player_dict['Player'] = name_cell.text.strip()
            
            # Extract Player ID (e.g., extracts 'wesleda01' from '/players/w/wesleda01.html')
            link_tag = name_cell.find('a')
            if link_tag and 'href' in link_tag.attrs:
                href = link_tag['href']
                player_id = href.replace('/players/', '').replace('.html', '')
                player_dict['PlayerID'] = player_id
            else:
                player_dict['PlayerID'] = None
        else:
            continue

        # --- Extract Team ---
        team_cell = row.find('td', {'data-stat': 'team_name_abbr'})
        if team_cell:
            player_dict['Team'] = team_cell.text.strip()
        else:
            player_dict['Team'] = "N/A"

        # --- Extract All Other Stats Columns ---
        for cell in row.find_all('td'):
            stat_name = cell.get('data-stat')
            # Skip columns we already processed
            if stat_name and stat_name not in ['player', 'name_display', 'team_name_abbr']:
                player_dict[stat_name] = cell.text.strip()
        
        players_data.append(player_dict)

    return pd.DataFrame(players_data)

def process_duplicates(df):
    """
    Handles players who played for multiple teams.
    Prioritizes the 'TOT' (Total) row or the first entry if TOT is missing.
    """
    if df.empty: 
        log_msg("DataFrame is empty, no duplicates to process.")
        return df
        
    log_msg("Processing duplicates and multiple teams...")
    initial_count = len(df)
    
    # Assign priority: 0 for 'TOT' (Total) rows, 1 for specific teams
    df['priority'] = df['Team'].apply(lambda x: 0 if x in ['2TM', '3TM', '4TM', 'TOT'] else 1)
    
    # Sort by Player name and Priority (0 comes first)
    df = df.sort_values(by=['Player', 'priority'])
    
    # Drop duplicates keeping the first occurrence (which should be TOT due to sorting)
    df_clean = df.drop_duplicates(subset=['Player'], keep='first')
    df_clean = df_clean.drop(columns=['priority'])
    
    final_count = len(df_clean)
    log_msg(f"Initial players: {initial_count} -> Final unique players: {final_count}")
    return df_clean

def get_player_physical_stats(html_content):
    """
    Extracts Height (cm) and Weight (kg) from a specific player's profile page.
    Uses multiple Regex patterns to handle different data formats.
    """
    if not html_content: 
        return None, None

    soup = BeautifulSoup(html_content, 'html.parser')
    
    # Look in the 'info' or 'meta' div
    info_div = soup.find('div', {'id': 'info'}) or soup.find('div', {'id': 'meta'})
    
    height_cm = None
    weight_kg = None
    
    if info_div:
        text_content = info_div.get_text(" ", strip=True)
        
        # PATTERN 1: Metric format inside parentheses (e.g., "(198cm, 95kg)")
        metric_match = re.search(r'\((\d+)cm[,\s]+(\d+)kg\)', text_content)
        if metric_match:
            height_cm = metric_match.group(1)
            weight_kg = metric_match.group(2)
            return height_cm, weight_kg
        
        # PATTERN 2: Metric format separated
        h_match = re.search(r'(\d+)\s*cm', text_content, re.IGNORECASE)
        w_match = re.search(r'(\d+)\s*kg', text_content, re.IGNORECASE)
        
        if h_match:
            height_cm = h_match.group(1)
        if w_match:
            weight_kg = w_match.group(1)
        
        # PATTERN 3: Imperial conversion (if metric not found)
        if not height_cm or not weight_kg:
            # Look for Feet-Inches (e.g., 6-6 or 6'6")
            imperial_height = re.search(r"(\d+)[-\'](\d+)", text_content)
            imperial_weight = re.search(r"(\d+)\s*lb", text_content, re.IGNORECASE)
            
            if imperial_height and not height_cm:
                feet = int(imperial_height.group(1))
                inches = int(imperial_height.group(2))
                # Convert: 1 ft = 30.48 cm, 1 in = 2.54 cm
                height_cm = str(int(feet * 30.48 + inches * 2.54))
            
            if imperial_weight and not weight_kg:
                pounds = int(imperial_weight.group(1))
                # Convert: 1 lb = 0.453592 kg
                weight_kg = str(int(pounds * 0.453592))

    return height_cm, weight_kg

# ==========================================
# 2. MAIN SCRIPT EXECUTION
# ==========================================

if __name__ == "__main__":
    log_msg(f"--- STARTING PLAYER SCRAPING SCRIPT ---")
    log_msg(f"Log saved at: {log_path}")

    # Setup Selenium
    chrome_options = Options()
    chrome_options.add_argument("--headless") # Run in background
    chrome_options.add_argument("--disable-blink-features=AutomationControlled") 
    chrome_options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36")
    
    try:
        service = Service(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=chrome_options)
        log_msg("Browser launched successfully.")

        # --- PHASE 1: Main Stats Table ---
        main_url = "https://www.basketball-reference.com/leagues/NBA_2005_per_game.html"
        log_msg(f"1. Accessing main page: {main_url}")
        
        driver.get(main_url)
        time.sleep(5)
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight/2);")
        
        df_raw = parse_stats(driver.page_source)
        df_final = process_duplicates(df_raw)
        
        if df_final.empty:
            log_error("No data extracted from main table. Stopping script.")
            driver.quit()
            exit()

        # --- PHASE 2: Physical Details ---
        log_msg(f"\n--- PHASE 2: Downloading physical details for {len(df_final)} players ---")
        
        heights = []
        weights = []
        
        total_players = len(df_final)
        
        # Loop through players to get detailed stats
        for index, row in enumerate(df_final.itertuples(), 1):
            player_id = row.PlayerID
            player_name = row.Player
            
            h, w = None, None
            
            if player_id:
                # Construct individual player URL
                full_link = f"https://www.basketball-reference.com/players/{player_id}.html"
                
                try:
                    driver.get(full_link)
                    time.sleep(1)  # Pause to be polite and avoid IP bans
                    
                    h, w = get_player_physical_stats(driver.page_source)
                    
                    # Log result
                    if h and w:
                        log_msg(f"[{index}/{total_players}] {player_name}: {h}cm, {w}kg ")
                    else:
                        log_msg(f"[{index}/{total_players}] {player_name}: Data not found")
                        
                except Exception as e:
                    log_error(f"Error scraping physical stats for {player_name} ({player_id}): {e}")
            else:
                log_msg(f"[{index}/{total_players}] {player_name}: No PlayerID found")
            
            heights.append(h)
            weights.append(w)

        # Append new columns to DataFrame
        df_final['Height_cm'] = heights
        df_final['Weight_kg'] = weights

        # --- SAVE DATA ---
        output_filename = 'scraping/2_players_0405.csv'
        df_final.to_csv(output_filename, index=False)
        
        log_msg(f"\nCOMPLETED! Data saved to {output_filename}")

    except Exception as main_e:
        log_error(f"CRITICAL SCRIPT ERROR: {main_e}")
    
    finally:
        if 'driver' in locals():
            driver.quit()
            log_msg("Browser closed.")
        log_msg("--- END OF SCRIPT ---")