import pandas as pd
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from bs4 import BeautifulSoup
import re
import time
import os
import random
from datetime import datetime

# --- HELPER FUNCTIONS ---

def classify_action(text):
    """
    Classifies the type of event based on the description text.
    """
    text_lower = text.lower()
    
    # Shot attempts
    if 'makes' in text_lower and any(x in text_lower for x in ['jump shot', 'layup', 'dunk', 'hook shot']):
        return 'made_shot'
    elif 'misses' in text_lower and any(x in text_lower for x in ['jump shot', 'layup', 'dunk', 'hook shot']):
        return 'missed_shot'
    
    # Free Throws
    elif 'makes free throw' in text_lower:
        return 'made_free_throw'
    elif 'misses free throw' in text_lower:
        return 'missed_free_throw'
    
    # Other stats
    elif 'enters the game for' in text_lower:
        return 'substitution'
    elif 'rebound' in text_lower:
        return 'rebound'
    elif 'turnover' in text_lower:
        return 'turnover'
    elif 'foul' in text_lower:
        return 'foul'
    elif 'timeout' in text_lower:
        return 'timeout'
    elif 'jump ball' in text_lower:
        return 'jump_ball'
    elif 'violation' in text_lower:
        return 'violation'
    
    # Steals and Blocks (ensuring they aren't duplicates of other events)
    elif 'steal' in text_lower and 'turnover' not in text_lower:
        return 'steal'
    elif 'block' in text_lower and 'misses' not in text_lower:
        return 'block'
    
    # Game Flow
    elif 'ejected' in text_lower:
        return 'ejection'
    elif 'start of' in text_lower or 'end of' in text_lower:
        return 'period_marker'
    
    else:
        return 'other'

def extract_players(text):
    """
    Extracts player IDs from the HTML links (e.g., /players/b/bryanko01.html).
    """
    pattern = r'/players/([^"]+)\.html'
    return re.findall(pattern, str(text))

def extract_substitution_info(text):
    """
    Identifies who entered and who left the game during a substitution.
    """
    if 'enters the game for' not in text.lower():
        return None, None
    players = extract_players(text)
    # Usually [Player In, Player Out]
    if len(players) >= 2:
        return players[0], players[1]
    return None, None

def time_to_seconds(time_str):
    """
    Converts a time string MM:SS.S into total seconds.
    """
    try:
        parts = str(time_str).split(':')
        if len(parts) == 2:
            minutes = int(parts[0])
            seconds = float(parts[1])
            return minutes * 60 + seconds
        return 0.0
    except:
        return 0.0

# --- QUARTER PROCESSING LOGIC ---

def process_game_quarters(df):
    """
    Calculates the quarter/period based on the game clock resetting.
    In the NBA, the clock counts down from 12:00 (720s) to 0:00.
    If the current time (in seconds) is GREATER than the previous time, 
    it means the clock reset for a new quarter.
    """
    if df.empty:
        return df
    
    quarters = []
    current_quarter = 1
    # Initialize with 12:00 minutes (720 seconds)
    prev_time_seconds = 720.0 
    
    # Reset index to ensure iteration order matches
    df = df.reset_index(drop=True)
    
    for _, row in df.iterrows():
        time_str = str(row['time'])
        curr_time_sec = time_to_seconds(time_str)
        
        # Check for time reset (indicating new period)
        if curr_time_sec > prev_time_seconds:
            current_quarter += 1
            
        quarters.append(current_quarter)
        prev_time_seconds = curr_time_sec
        
    df['quarter'] = quarters
    return df

# --- DRIVER SETUP ---

def setup_driver():
    """
    Configures the Selenium Chrome driver with headless options.
    """
    options = Options()
    options.add_argument('--headless')
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    # Disable images to speed up loading
    options.add_argument('--blink-settings=imagesEnabled=false')
    options.add_argument('--disable-blink-features=AutomationControlled')
    options.add_argument("user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36")
    
    driver = webdriver.Chrome(options=options)
    return driver

# --- SCRAPING FUNCTION ---

def scrape_hybrid(driver, url):
    """
    Loads the page with Selenium, then parses the table with BeautifulSoup.
    """
    try:
        driver.get(url)
        # Use lxml for faster parsing
        soup = BeautifulSoup(driver.page_source, 'lxml')
        
        table = soup.find("table", id="pbp")
        if not table:
            return pd.DataFrame()

        rows = table.find_all("tr")
        data = []
        
        for row in rows:
            cells = row.find_all("td")
            # Skip header rows or empty rows
            if len(cells) < 6:
                continue
            
            # Extract raw cell data
            time_val = cells[0].get_text().strip()
            away_html = cells[1].decode_contents()
            away_text = cells[1].get_text().strip()
            score = cells[3].get_text().strip()
            home_html = cells[5].decode_contents()
            home_text = cells[5].get_text().strip()
            
            # Determine which team performed the action
            is_home_team = None
            action_html = ""
            
            if away_text:
                is_home_team = False 
                action_html = away_html
            elif home_text:
                is_home_team = True
                action_html = home_html
            else:
                continue # Skip rows with no action text
            
            # Parse action details
            action_type = classify_action(action_html)
            players = extract_players(action_html)
            
            # Handle substitution specifics
            player_in, player_out = None, None
            if action_type == 'substitution':
                player_in, player_out = extract_substitution_info(action_html)
            
            # Clean description text
            clean_desc = BeautifulSoup(action_html, 'lxml').get_text().strip()
            
            data.append({
                'quarter': 1, # Placeholder, will be calculated later
                'time': time_val,
                'team_home': is_home_team,
                'action_type': action_type,
                'description': clean_desc,
                'score': score,
                'players': ', '.join(players) if players else None,
                'player_in': player_in,
                'player_out': player_out
            })
            
        return pd.DataFrame(data)
        
    except Exception as e:
        raise e

# --- LOGGING MANAGEMENT ---

def update_log(file_path, game_id, status, message=""):
    """
    Updates the log CSV file with the status of a specific game.
    """
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    # Create directory if it doesn't exist
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    
    # Create file with header if it doesn't exist
    if not os.path.exists(file_path):
        with open(file_path, 'w') as f:
            f.write("timestamp,game_id,status,message\n")
            
    clean_message = str(message).replace("\n", " ").replace(",", ";")
    
    with open(file_path, 'a') as f:
        f.write(f"{timestamp},{game_id},{status},{clean_message}\n")

def load_processed_games(file_path):
    """
    Reads the log file to find games that have already been successfully scraped.
    """
    if not os.path.exists(file_path):
        return set()
    try:
        df_log = pd.read_csv(file_path)
        # Only consider games marked as SUCCESS
        return set(df_log[df_log['status'] == 'SUCCESS']['game_id'].astype(str).tolist())
    except:
        return set()

# --- MAIN EXECUTION ---

def main():
    # File configurations
    games_file = "scraping/1_games_2425.csv"
    log_file = "scraping/log/log_4_pbp_2425.csv"
    output_csv = "scraping/4_pbp_2425.csv"
    
    if not os.path.exists(games_file):
        print(f"File {games_file} not found.")
        return

    # Ensure output directory exists
    os.makedirs(os.path.dirname(output_csv), exist_ok=True)

    # Retry Logic Parameters
    MAX_RETRIES = 3
    current_retry = 0
    
    while current_retry < MAX_RETRIES:
        
        # 1. Load updated data
        games = pd.read_csv(games_file)
        processed = load_processed_games(log_file)
        
        # 2. Filter games to scrape (exclude those already in 'processed')
        # Extract ID from link to compare
        games['temp_id'] = games['Box_Score_Link'].apply(
            lambda x: x.split("/")[-1].replace(".html", "").replace("/boxscores/pbp/", "")
        )
        games_to_scrape = games[~games['temp_id'].isin(processed)]
        
        total_to_do = len(games_to_scrape)
        
        print(f"\n--- STARTING ATTEMPT {current_retry + 1}/{MAX_RETRIES} ---")
        print(f"Total Games: {len(games)} | Completed: {len(processed)} | Remaining: {total_to_do}")
        
        if total_to_do == 0:
            print("All games have been successfully scraped!")
            break

        driver = setup_driver()
        counter = 0
        
        try:
            for _, row in games_to_scrape.iterrows():
                link = row['Box_Score_Link']
                
                # Fix link format to point to Play-by-Play (pbp)
                if "/boxscores/pbp/" not in link:
                    pbp_link = link.replace("/boxscores/", "/boxscores/pbp/")
                else:
                    pbp_link = link
                    
                game_id = pbp_link.split("/")[-1].replace(".html", "")
                
                # Print progress (overwrite line)
                print(f"[{counter+1}/{total_to_do}] Processing {game_id} ...", end="\r")
                
                try:
                    # Execute Scrape
                    df = scrape_hybrid(driver, pbp_link)
                    
                    if not df.empty:
                        df['game_id'] = game_id
                        
                        # Calculate quarters immediately
                        df = process_game_quarters(df)
                        
                        # Reorder columns for clarity
                        cols = ['game_id'] + [c for c in df.columns if c != 'game_id']
                        df = df[cols]
                        
                        # Append immediately to CSV
                        file_exists = os.path.isfile(output_csv)
                        df.to_csv(output_csv, mode='a', header=not file_exists, index=False)
                        
                        update_log(log_file, game_id, "SUCCESS")
                    else:
                        update_log(log_file, game_id, "EMPTY", "No data found in table")
                    
                    # Random sleep to mimic human behavior
                    time.sleep(random.uniform(2.0, 3.5))
                    
                except Exception as e:
                    print(f"\nError on {game_id}: {e}")
                    update_log(log_file, game_id, "ERROR", e)
                    # Don't crash script; log and continue. The outer while loop will retry later.
                    time.sleep(5)
                
                counter += 1
                
        except KeyboardInterrupt:
            print("\n\nManual stop detected! Data processed so far is saved.")
            driver.quit()
            return # Exit script completely
            
        finally:
            driver.quit()
            
        # Increment retry counter
        current_retry += 1
        
        # Delay before next mass attempt (if needed)
        if current_retry < MAX_RETRIES:
            print(f"\nAttempt {current_retry} finished. Waiting 10 seconds before checking for errors...")
            time.sleep(10)

    print("\nProcedure finished.")

if __name__ == "__main__":
    main()