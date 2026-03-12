import pandas as pd
import numpy as np

def parse_time(time_str):
    """
    Convert time from MM:SS.S format to total seconds
    
    Args:
        time_str: Time string in format MM:SS.S
        
    Returns:
        float: Total seconds, or None if input is NaN
    """
    if pd.isna(time_str):
        return None
    parts = str(time_str).split(':')
    minutes = float(parts[0])
    seconds = float(parts[1])
    return minutes * 60 + seconds

def get_quarter_duration(quarter):
    """
    Return the duration of a quarter in seconds
    
    Args:
        quarter: Quarter number (1-4 for regular, 5+ for overtime)
        
    Returns:
        int: Duration in seconds (720 for regular quarters, 300 for overtime)
    """
    if quarter <= 4:
        return 720  # 12 minutes
    else:
        return 300  # 5 minutes for overtime

def calculate_shot_clock_for_game(game_df):
    """
    Calculate shot clock for a single game.
    Shot clock starts at 24 seconds and resets when:
    - Made basket
    - Defensive rebound
    - Violation
    - Change of possession
    
    Args:
        game_df: DataFrame containing play-by-play data for one game
        
    Returns:
        DataFrame: Input data with added 'shot_clock' column
    """
    game_df = game_df.copy()
    game_df['shot_clock'] = 0.0
    
    # Events that reset shot clock to 24
    reset_24_events = ['made_shot', 'turnover']
    
    # Process each quarter separately (including overtime)
    for quarter in sorted(game_df['quarter'].unique()):
        quarter_mask = game_df['quarter'] == quarter
        quarter_data = game_df[quarter_mask].copy()
        
        current_shot_clock = 24.0
        last_time = None
        last_team = None
        
        for idx in quarter_data.index:
            row = quarter_data.loc[idx]
            current_time = row['time_seconds']
            current_team = row['team_home']
            action_type = row['action_type']
            description = str(row['description'])
            
            # Calculate elapsed time since last action
            if last_time is not None and current_time is not None:
                time_elapsed = last_time - current_time
                
                # If possession changes, reset shot clock
                if last_team is not None and current_team != last_team:
                    current_shot_clock = 24.0
                else:
                    # Subtract elapsed time from shot clock
                    current_shot_clock -= time_elapsed
                    
                    # Ensure shot clock doesn't go below zero
                    if current_shot_clock < 0:
                        current_shot_clock = 0.0
            
            # Handle events that reset shot clock
            if action_type in reset_24_events:
                # After a basket or turnover, possession changes
                game_df.loc[idx, 'shot_clock'] = current_shot_clock
                current_shot_clock = 24.0
                last_team = not current_team  # Change possession
                
            elif action_type == 'rebound':
                # Defensive rebound resets shot clock
                if 'Defensive rebound' in description:
                    game_df.loc[idx, 'shot_clock'] = current_shot_clock
                    current_shot_clock = 24.0
                    last_team = current_team
                # Offensive rebound may reset to 14 or maintain current value
                elif 'Offensive rebound' in description:
                    game_df.loc[idx, 'shot_clock'] = current_shot_clock
                    # If shot clock is under 14 seconds, reset to 14
                    if current_shot_clock < 14.0:
                        current_shot_clock = 14.0
                    last_team = current_team
                else:
                    game_df.loc[idx, 'shot_clock'] = current_shot_clock
                    
            elif action_type == 'violation':
                # Violations reset shot clock
                game_df.loc[idx, 'shot_clock'] = current_shot_clock
                current_shot_clock = 24.0
                last_team = not current_team
                
            elif action_type == 'foul':
                # Defensive fouls may reset shot clock
                game_df.loc[idx, 'shot_clock'] = current_shot_clock
                last_team = current_team
                
            elif action_type == 'missed_shot':
                game_df.loc[idx, 'shot_clock'] = current_shot_clock
                last_team = current_team
                
            else:
                # For other events, maintain current shot clock
                game_df.loc[idx, 'shot_clock'] = current_shot_clock
                last_team = current_team
            
            last_time = current_time
    
    # Round to one decimal place
    game_df['shot_clock'] = game_df['shot_clock'].round(1)
    
    return game_df

def calculate_shot_clock_all_games(df):
    """
    Calculate shot clock for all games in the database
    
    Args:
        df: DataFrame containing play-by-play data for multiple games
        
    Returns:
        DataFrame: Input data with added 'shot_clock' column for all games
    """
    df = df.copy()
    df['time_seconds'] = df['time'].apply(parse_time)
    
    # List to hold all processed dataframes
    processed_games = []
    
    # Get list of all unique games
    unique_games = df['game_id'].unique()
    
    print(f"Total games to process: {len(unique_games)}")
    print("="*80)
    
    # Process each game separately
    for i, game_id in enumerate(unique_games, 1):
        game_mask = df['game_id'] == game_id
        game_df = df[game_mask].copy()
        
        # Game information
        max_quarter = game_df['quarter'].max()
        has_overtime = max_quarter > 4
        total_actions = len(game_df)
        
        overtime_info = f" (with {max_quarter - 4} OT)" if has_overtime else ""
        print(f"[{i}/{len(unique_games)}] Processing game: {game_id}{overtime_info}")
        print(f"     Quarters: {sorted(game_df['quarter'].unique())}, Actions: {total_actions}")
        
        # Calculate shot clock for this game
        game_with_shot_clock = calculate_shot_clock_for_game(game_df)
        
        # Add to list
        processed_games.append(game_with_shot_clock)
    
    # Combine all processed dataframes
    result_df = pd.concat(processed_games, ignore_index=True)
    
    print("\n" + "="*80)
    print("PROCESSING COMPLETED!")
    print("="*80)
    
    return result_df

def main():
    """Main execution function"""
    # Load dataset
    print("Loading dataset...")
    df = pd.read_csv("5_pbp_lineup_0405_FULL.csv")
    
    print(f"Dataset loaded: {len(df)} rows")
    print(f"Games in database: {df['game_id'].nunique()}")
    
    # Load and merge shooting data
    print("\nMerging shooting data...")
    df_shoot = pd.read_csv("3_shoot_0405.csv")
    
    # Select relevant columns from shooting data
    cols_shoot = ['game_id', 'squadra_casa', 'quarto', 'tempo', 'x_pos', 'y_pos', 'player_id', 'fatto']
    df_shoot_subset = df_shoot[cols_shoot]
    
    # Perform left join
    df = pd.merge(
        df, 
        df_shoot_subset, 
        left_on=['game_id', 'team_home', 'quarter', 'time'],
        right_on=['game_id', 'squadra_casa', 'quarto', 'tempo'], 
        how='left'
    )
    
    # Remove duplicate columns from shooting data
    df = df.drop(columns=['squadra_casa', 'quarto', 'tempo'])
    
    print("Shooting data merged successfully")
    
    # Action type corrections
    print("\nCorrecting action types...")
    df.loc[df["description"].str.contains("makes 2-pt", na=False), "action_type"] = "made_shot"
    df.loc[df["description"].str.contains("misses 2-pt", na=False), "action_type"] = "missed_shot"
    df.loc[df["description"].str.contains("makes technical free throw", na=False), "action_type"] = "made_free_throw"
    df.loc[df["description"].str.contains("misses technical free throw", na=False), "action_type"] = "missed_free_throw"
    df.loc[df["description"].str.contains("makes flagrant free throw", na=False), "action_type"] = "made_free_throw"
    df.loc[df["description"].str.contains("misses flagrant free throw", na=False), "action_type"] = "missed_free_throw"
    df.loc[df["description"].str.contains("Defensive three seconds", na=False), "action_type"] = "foul"
    
    print("Action types corrected")
    print()
    
    # Calculate shot clock for all games
    df_with_shot_clock = calculate_shot_clock_all_games(df)
    
    # Save result
    output_file = '6_final_0405.csv'
    df_with_shot_clock.to_csv(output_file, index=False)
    print(f"\nFile saved: {output_file}")
    
    print("\n" + "="*80)
    print("COMPLETED!")
    print("="*80)

if __name__ == "__main__":
    main()