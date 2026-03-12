import time
import re
import pandas as pd
import os
import logging
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options

def setup_logging(log_path):
    """
    Configures the logging system to write to both file and console.
    """
    # Create directory if it doesn't exist
    log_dir = os.path.dirname(log_path)
    if not os.path.exists(log_dir):
        os.makedirs(log_dir)

    # Basic configuration
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S',
        handlers=[
            logging.FileHandler(log_path, mode='w', encoding='utf-8'), # Write to file
            logging.StreamHandler()  # Write to console
        ]
    )

def extract_shot_data(driver, url, game_id):
    """
    Extracts shot data from a Basketball Reference shot chart page.
    """
    
    try:
        driver.get(url)
        
        # Wait for page to load
        time.sleep(2)
        
        # List to hold all shots
        all_shots = []
        
        # Find the two shot areas (Visitor Team and Home Team)
        shot_areas = driver.find_elements(By.CLASS_NAME, "shot-area")
        
        if len(shot_areas) != 2:
            logging.warning(f"WARNING: Found {len(shot_areas)} shot areas instead of 2 for game {game_id}")
            return pd.DataFrame()  # Return empty DataFrame
        
        # Process each area (First is usually Visitor, Second is Home)
        for idx, area in enumerate(shot_areas):
            is_home = (idx == 1)  # 0 = Visitor (False), 1 = Home (True)
            team_label = "Home" if is_home else "Away"
            
            # Find all shot divs within this area
            shots = area.find_elements(By.CSS_SELECTOR, "div[tip]")
            
            logging.info(f"   -> Team {team_label}: found {len(shots)} shots")
            
            for shot in shots:
                try:
                    # Extract coordinates from the style attribute (top/left)
                    style = shot.get_attribute("style")
                    top_match = re.search(r'top:\s*(\d+)px', style)
                    left_match = re.search(r'left:\s*(\d+)px', style)
                    
                    if not top_match or not left_match:
                        continue
                    
                    y_pos = int(top_match.group(1))
                    x_pos = int(left_match.group(1))
                    
                    # Extract info from class names
                    classes = shot.get_attribute("class")
                    
                    # Extract Quarter (e.g., "q-1" -> 1)
                    quarter_match = re.search(r'q-(\d+)', classes)
                    quarter = int(quarter_match.group(1)) if quarter_match else None
                    
                    # Extract Player ID (e.g., "p-mingya01" -> "mingya01")
                    player_match = re.search(r'p-([a-z]+\d+)', classes)
                    player_id = player_match.group(1) if player_match else None
                    
                    # Determine if the shot was made
                    made = 'make' in classes
                    
                    # Extract info from tooltip attribute
                    tip = shot.get_attribute("tip")
                    
                    # Extract time remaining (e.g., "10:48.0")
                    time_match = re.search(r'(\d+):(\d+\.\d+)\s+remaining', tip)
                    if time_match:
                        time_remaining = f"{time_match.group(1)}:{time_match.group(2)}"
                    else:
                        time_remaining = None
                    
                    # Create shot record
                    shot_data = {
                        'game_id': game_id,
                        'is_home_team': is_home,
                        'x_pos': x_pos,
                        'y_pos': y_pos,
                        'quarter': quarter,
                        'time_remaining': time_remaining,
                        'player_id': player_id,
                        'is_made': made
                    }
                    
                    all_shots.append(shot_data)
                    
                except Exception as e:
                    logging.error(f"    Error processing a single shot: {e}")
                    continue
        
        # Create DataFrame
        df = pd.DataFrame(all_shots)
        
        logging.info(f"   Total shots extracted for game: {len(df)}")
        
        return df
        
    except Exception as e:
        logging.error(f"ERROR loading page {url}: {e}")
        return pd.DataFrame()  # Return empty DataFrame on error

def save_to_database(df, filename):
    """
    Saves the DataFrame to a CSV file (database).
    """
    try:
        # Ensure directory exists
        os.makedirs(os.path.dirname(filename), exist_ok=True)
        df.to_csv(filename, index=False)
        logging.info(f"DATA SUCCESSFULLY SAVED TO: {filename}")
    except Exception as e:
        logging.error(f"Error saving CSV: {e}")

if __name__ == "__main__":
    
    # --- LOGGING CONFIGURATION ---
    log_filename = "scraping/log/log_3_shoot_2425.txt"
    setup_logging(log_filename)
    
    logging.info("="*60)
    logging.info("SHOT CHART DATA EXTRACTION - MULTIPLE GAMES - START")
    logging.info("="*60)

    # Configure Selenium Options
    chrome_options = Options()
    chrome_options.add_argument('--headless')  # Run without UI
    chrome_options.add_argument('--no-sandbox')
    chrome_options.add_argument('--disable-dev-shm-usage')
    chrome_options.add_argument('--disable-blink-features=AutomationControlled')
    chrome_options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36')
    
    driver = webdriver.Chrome(options=chrome_options)
    
    try:
        # Load the input file containing game list
        input_csv = "scraping/1_games_2425.csv"
        if not os.path.exists(input_csv):
            logging.critical(f"Input file not found: {input_csv}")
            raise FileNotFoundError(f"File not found: {input_csv}")

        df_games = pd.read_csv(input_csv)
        logging.info(f"Found {len(df_games)} games to process in {input_csv}")
        
        # List to hold all DataFrames
        all_dataframes = []
        
        # Statistics counters
        successful_games = 0
        failed_games = 0
        total_shots = 0
        
        # Iterate over all games
        for idx, game in df_games.iterrows():
            try:
                # Extract game ID from link (assuming standard BR format)
                # Box_Score_Link usually looks like: https://www.basketball-reference.com/boxscores/202411010CHO.html
                # We need the ID: 202411010CHO
                game_url_suffix = game['Box_Score_Link'][-17:]
                logging.info(f"[{idx+1}/{len(df_games)}] Processing game: {game_url_suffix}")
                
                game_id = game['Box_Score_Link'][-17:-5]  # Extract ID part
                url = f"https://www.basketball-reference.com/boxscores/shot-chart/{game_id}.html"
                
                # Extract Data
                df_game = extract_shot_data(driver, url, game_id)
                
                # Check if extraction was successful
                if not df_game.empty:
                    all_dataframes.append(df_game)
                    successful_games += 1
                    total_shots += len(df_game)
                    logging.info(f" Success - {len(df_game)} shots extracted")
                else:
                    failed_games += 1
                    logging.warning(f" Failed - No data extracted for {game_id}")
                
                # Pause between requests
                time.sleep(2)
            except Exception as e:
                logging.error(f"Critical error in loop for game {idx}: {e}")
                failed_games += 1
        
        # Combine all DataFrames into one
        if all_dataframes:
            logging.info("Concatenating DataFrames...")
            df_final = pd.concat(all_dataframes, ignore_index=True)
            
            # Save to CSV
            save_to_database(df_final, 'scraping/3_shoot_2425.csv')
            
            # Final summary log
            logging.info("-" * 30)
            logging.info(f"FINAL STATISTICS:")
            logging.info(f"Games processed successfully: {successful_games}")
            logging.info(f"Games failed: {failed_games}")
            logging.info(f"Total shots saved: {total_shots}")
            logging.info("-" * 30)
            
        else:
            logging.warning("WARNING: No data extracted from any game!")
    
    except Exception as e:
        logging.critical(f"GENERAL SCRIPT ERROR: {e}", exc_info=True)
    
    finally:
        driver.quit()
        logging.info("Browser closed. Process completed.")