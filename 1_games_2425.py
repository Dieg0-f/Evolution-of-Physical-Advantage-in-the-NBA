import os
import time
from datetime import datetime
import pandas as pd
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

def setup_driver():
    """
    Configures and returns the Selenium Chrome driver.
    """
    chrome_options = Options()
    chrome_options.add_argument('--headless')  # Run in background
    chrome_options.add_argument('--no-sandbox')
    chrome_options.add_argument('--disable-dev-shm-usage')
    # Use a standard User-Agent to avoid detection
    chrome_options.add_argument('--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36')
    
    driver = webdriver.Chrome(options=chrome_options)
    return driver

def scrape_month_games(driver, url, month_name):
    """
    Scrapes games for a single month given a URL.
    """
    print(f"\n{'='*60}")
    print(f"Downloading games for: {month_name}...")
    print(f"{'='*60}")
    
    try:
        driver.get(url)
        
        # Wait for the schedule table to load
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "schedule"))
        )
        
        time.sleep(2)  # Short buffer to ensure DOM settles
        
        page_source = driver.page_source
        soup = BeautifulSoup(page_source, 'html.parser')
        
        table = soup.find('table', {'id': 'schedule'})
        
        if not table:
            print(f" Table not found for {month_name}")
            return []
        
        games_data = []
        tbody = table.find('tbody')
        rows = tbody.find_all('tr') if tbody else []
        
        print(f"Found {len(rows)} rows for {month_name}")
        
        for row in rows:
            try:
                # Skip header rows (Basketball-reference repeats headers occasionally)
                if row.get('class') and 'thead' in row.get('class'):
                    continue
                
                # --- Extract Data Fields ---
                
                # Date
                date_cell = row.find('th', {'data-stat': 'date_game'})
                if not date_cell: continue
                date_link = date_cell.find('a')
                date = date_link.text.strip() if date_link else ''
                
                # If there is no date, it's likely a separator row
                if not date: continue
                
                # Start Time
                time_cell = row.find('td', {'data-stat': 'game_start_time'})
                game_time = time_cell.text.strip() if time_cell else ''
                
                # Visitor Team
                visitor_cell = row.find('td', {'data-stat': 'visitor_team_name'})
                visitor_team = visitor_cell.find('a').text.strip() if visitor_cell and visitor_cell.find('a') else ''
                
                # Visitor Points
                visitor_pts_cell = row.find('td', {'data-stat': 'visitor_pts'})
                visitor_pts = visitor_pts_cell.text.strip() if visitor_pts_cell else ''
                
                # Home Team
                home_cell = row.find('td', {'data-stat': 'home_team_name'})
                home_team = home_cell.find('a').text.strip() if home_cell and home_cell.find('a') else ''
                
                # Home Points
                home_pts_cell = row.find('td', {'data-stat': 'home_pts'})
                home_pts = home_pts_cell.text.strip() if home_pts_cell else ''
                
                # Box Score Link
                box_score_cell = row.find('td', {'data-stat': 'box_score_text'})
                box_score_link = ''
                if box_score_cell and box_score_cell.find('a'):
                    box_score_link = 'https://www.basketball-reference.com' + box_score_cell.find('a')['href']
                
                # Overtime
                overtime_cell = row.find('td', {'data-stat': 'overtimes'})
                overtime = overtime_cell.text.strip() if overtime_cell else ''
                
                # Attendance
                attendance_cell = row.find('td', {'data-stat': 'attendance'})
                attendance = attendance_cell.text.strip() if attendance_cell else ''
                
                # Arena
                arena_cell = row.find('td', {'data-stat': 'arena_name'})
                arena = arena_cell.text.strip() if arena_cell else ''
                
                # Notes/Remarks
                notes_cell = row.find('td', {'data-stat': 'game_remarks'})
                notes = notes_cell.text.strip() if notes_cell else ''
                
                # Only add if we have both team names
                if visitor_team and home_team:
                    games_data.append({
                        'Month': month_name,
                        'Date': date,
                        'Time': game_time,
                        'Visitor_Team': visitor_team,
                        'Visitor_Points': int(visitor_pts) if visitor_pts.isdigit() else None,
                        'Home_Team': home_team,
                        'Home_Points': int(home_pts) if home_pts.isdigit() else None,
                        'Overtime': overtime,
                        'Attendance': attendance,
                        'Arena': arena,
                        'Notes': notes,
                        'Box_Score_Link': box_score_link
                    })
            
            except Exception as e:
                print(f"   Error parsing row: {e}")
                continue
        
        print(f"Extracted {len(games_data)} games from {month_name}")
        return games_data
    
    except Exception as e:
        print(f"Error scraping {month_name}: {e}")
        return []

def scrape_full_season(year='2025'):
    """
    Main controller to scrape all games for a specific season.
    """
    base_url = 'https://www.basketball-reference.com'
    
    # List of months to iterate through
    # Note: URL parameter usually lowercase, Display name capitalized
    months = [
        ('november', 'November'),
        ('december', 'December'),
        ('january', 'January'),
        ('february', 'February'),
        ('march', 'March'),
        ('april', 'April'),
        ('may', 'May'),
        ('june', 'June')
    ]
    
    print("Initializing browser...")
    driver = setup_driver()
    
    all_games = []
    
    try:
        for month_code, month_name in months:
            url = f"{base_url}/leagues/NBA_{year}_games-{month_code}.html"
            
            # Scrape the specific month
            month_games = scrape_month_games(driver, url, month_name)
            all_games.extend(month_games)
            
            # Sleep to be polite to the server
            time.sleep(2)
        
    finally:
        driver.quit()
        print("\nBrowser closed")
    
    return all_games

def analyze_and_save(games_data, year='2025'):
    """
    Processes the raw data list into a DataFrame, adds stats, and saves to CSV.
    """
    if not games_data:
        print("No data to save.")
        return None
    
    # Create DataFrame
    df = pd.DataFrame(games_data)
    
    # --- Calculated Columns ---
    
    # Determine Winner
    df['Winner'] = df.apply(
        lambda row: row['Home_Team'] if row['Home_Points'] and row['Visitor_Points'] and row['Home_Points'] > row['Visitor_Points'] 
        else row['Visitor_Team'] if row['Home_Points'] and row['Visitor_Points'] and row['Visitor_Points'] > row['Home_Points']
        else 'TIE', 
        axis=1
    )
    
    # Calculate Point Margin
    df['Margin'] = df.apply(
        lambda row: abs(row['Home_Points'] - row['Visitor_Points']) if row['Home_Points'] and row['Visitor_Points'] else None,
        axis=1
    )
    
    # Calculate Total Points
    df['Total_Points'] = df.apply(
        lambda row: row['Home_Points'] + row['Visitor_Points'] if row['Home_Points'] and row['Visitor_Points'] else None,
        axis=1
    )
    
    # --- Save to CSV ---
    
    # Ensure directory exists
    output_dir = 'scraping'
    os.makedirs(output_dir, exist_ok=True)

    csv_filename = f'{output_dir}/games_{year}.csv'
    df.to_csv(csv_filename, index=False, encoding='utf-8')
    
    print(f"\n{'='*60}")
    print(f"DATA SAVED TO: {csv_filename}")
    print(f"{'='*60}")
    
    # --- Generate Statistics ---
    
    print(f"\n{'='*60}")
    print(f"SEASON STATISTICS {int(year)-1}-{year}")
    print(f"{'='*60}")
    print(f"Total Games: {len(df)}")
    print(f"Overtime Games: {len(df[df['Overtime'] != ''])}")
    print(f"Unique Teams: {pd.concat([df['Visitor_Team'], df['Home_Team']]).nunique()}")
    
    # Games per Month
    print(f"\n{'='*60}")
    print(f"GAMES PER MONTH")
    print(f"{'='*60}")
    # Reindex ensures months appear in chronological order even if some are missing data
    games_per_month = df.groupby('Month').size().reindex(
        ['November', 'December', 'January', 'February', 'March', 'April', 'May', 'June'],
        fill_value=0
    )
    for month, count in games_per_month.items():
        print(f"{month:12s}: {count:3d} games")
    
    # Special Notes
    special_games = df[df['Notes'] != '']
    if not special_games.empty:
        print(f"\n{'='*60}")
        print(f"GAMES WITH SPECIAL NOTES ({len(special_games)} total)")
        print(f"{'='*60}")
        for _, game in special_games.head(10).iterrows():
            print(f"\n{game['Date']}: {game['Visitor_Team']} @ {game['Home_Team']}")
            print(f"  Result: {game['Visitor_Points']}-{game['Home_Points']}")
            print(f"  Note: {game['Notes']}")
    
    # Top 5 Scoring Games
    print(f"\n{'='*60}")
    print(f"TOP 5 HIGHEST SCORING GAMES")
    print(f"{'='*60}")
    if 'Total_Points' in df.columns and df['Total_Points'].notna().any():
        top_scoring = df.nlargest(5, 'Total_Points')
        for _, game in top_scoring.iterrows():
            print(f"{game['Date']:20s} | {game['Visitor_Team']:25s} {game['Visitor_Points']:3.0f} @ {game['Home_Team']:25s} {game['Home_Points']:3.0f} | Total: {game['Total_Points']:.0f}")
    
    # Wins per Team
    print(f"\n{'='*60}")
    print(f"TOP 10 TEAMS BY WINS")
    print(f"{'='*60}")
    wins = df[df['Winner'] != 'TIE']['Winner'].value_counts().head(10)
    for team, count in wins.items():
        print(f"{team:30s}: {count:3d} wins")
    
    return df

def main():
    """
    Main execution function.
    """
    target_year = '2025'
    
    print("\n" + "="*60)
    print(f"NBA SCRAPER - SEASON {int(target_year)-1}-{target_year}")
    print("="*60)
    
    start_time = time.time()
    
    # 1. Scrape data
    games_data = scrape_full_season(year=target_year)
    
    # 2. Analyze and save
    df = analyze_and_save(games_data, year=target_year)
    
    elapsed_time = time.time() - start_time
    print(f"\n{'='*60}")
    print(f"COMPLETED IN {elapsed_time:.2f} seconds")
    print(f"{'='*60}\n")
    
    return df

if __name__ == "__main__":
    df = main()