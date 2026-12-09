def get_fallback(league):
    """Return hardcoded fallback data when live scraping fails."""
    if league == "epl":
        return _epl_fallback()
    if league == "ipl":
        return _ipl_fallback()
    if league == "f1":
        return _f1_fallback()
    if league == "wc":
        from scrapers.wc import scrape_wc
        return scrape_wc()
    return {"standings": [], "fixtures": []}


def _epl_fallback():
    # GW36 standings, 2025-26 EPL season
    standings = [
        {"position": 1,  "team": "Arsenal",                   "played": 36, "won": 24, "drawn": 7,  "lost": 5,  "gf": 68, "ga": 26, "gd": 42,  "points": 79, "form": []},
        {"position": 2,  "team": "Manchester City",           "played": 35, "won": 22, "drawn": 8,  "lost": 5,  "gf": 72, "ga": 32, "gd": 40,  "points": 74, "form": []},
        {"position": 3,  "team": "Manchester United",         "played": 36, "won": 18, "drawn": 11, "lost": 7,  "gf": 63, "ga": 48, "gd": 15,  "points": 65, "form": []},
        {"position": 4,  "team": "Liverpool",                 "played": 36, "won": 17, "drawn": 8,  "lost": 11, "gf": 60, "ga": 48, "gd": 12,  "points": 59, "form": []},
        {"position": 5,  "team": "Aston Villa",               "played": 36, "won": 17, "drawn": 8,  "lost": 11, "gf": 50, "ga": 46, "gd": 4,   "points": 59, "form": []},
        {"position": 6,  "team": "AFC Bournemouth",           "played": 36, "won": 13, "drawn": 16, "lost": 7,  "gf": 56, "ga": 52, "gd": 4,   "points": 55, "form": []},
        {"position": 7,  "team": "Brighton & Hove Albion",    "played": 36, "won": 14, "drawn": 11, "lost": 11, "gf": 52, "ga": 42, "gd": 10,  "points": 53, "form": []},
        {"position": 8,  "team": "Brentford",                 "played": 36, "won": 14, "drawn": 9,  "lost": 13, "gf": 52, "ga": 49, "gd": 3,   "points": 51, "form": []},
        {"position": 9,  "team": "Chelsea",                   "played": 36, "won": 13, "drawn": 10, "lost": 13, "gf": 55, "ga": 49, "gd": 6,   "points": 49, "form": []},
        {"position": 10, "team": "Everton",                   "played": 36, "won": 13, "drawn": 10, "lost": 13, "gf": 46, "ga": 46, "gd": 0,   "points": 49, "form": []},
        {"position": 11, "team": "Fulham",                    "played": 36, "won": 14, "drawn": 6,  "lost": 16, "gf": 44, "ga": 50, "gd": -6,  "points": 48, "form": []},
        {"position": 12, "team": "Sunderland",                "played": 36, "won": 12, "drawn": 12, "lost": 12, "gf": 37, "ga": 46, "gd": -9,  "points": 48, "form": []},
        {"position": 13, "team": "Newcastle United",          "played": 36, "won": 13, "drawn": 7,  "lost": 16, "gf": 50, "ga": 52, "gd": -2,  "points": 46, "form": []},
        {"position": 14, "team": "Leeds United",              "played": 36, "won": 10, "drawn": 14, "lost": 12, "gf": 48, "ga": 53, "gd": -5,  "points": 44, "form": []},
        {"position": 15, "team": "Crystal Palace",            "played": 35, "won": 11, "drawn": 11, "lost": 13, "gf": 38, "ga": 44, "gd": -6,  "points": 44, "form": []},
        {"position": 16, "team": "Nottingham Forest",         "played": 36, "won": 11, "drawn": 10, "lost": 15, "gf": 45, "ga": 47, "gd": -2,  "points": 43, "form": []},
        {"position": 17, "team": "Tottenham Hotspur",         "played": 36, "won": 9,  "drawn": 11, "lost": 16, "gf": 46, "ga": 55, "gd": -9,  "points": 38, "form": []},
        {"position": 18, "team": "West Ham United",           "played": 36, "won": 9,  "drawn": 9,  "lost": 18, "gf": 42, "ga": 62, "gd": -20, "points": 36, "form": []},
        {"position": 19, "team": "Burnley",                   "played": 36, "won": 4,  "drawn": 9,  "lost": 23, "gf": 37, "ga": 73, "gd": -36, "points": 21, "form": []},
        {"position": 20, "team": "Wolverhampton Wanderers",   "played": 36, "won": 3,  "drawn": 9,  "lost": 24, "gf": 25, "ga": 66, "gd": -41, "points": 18, "form": []},
    ]
    fixtures = [
        {"id": "epl_0",  "home": "Manchester City",         "away": "Crystal Palace",          "date": "2026-05-13", "week": 37, "played": False},
        {"id": "epl_1",  "home": "Aston Villa",             "away": "Liverpool",               "date": "2026-05-15", "week": 37, "played": False},
        {"id": "epl_2",  "home": "Manchester United",       "away": "Nottingham Forest",       "date": "2026-05-17", "week": 37, "played": False},
        {"id": "epl_3",  "home": "Brentford",               "away": "Crystal Palace",          "date": "2026-05-17", "week": 37, "played": False},
        {"id": "epl_4",  "home": "Everton",                 "away": "Sunderland",              "date": "2026-05-17", "week": 37, "played": False},
        {"id": "epl_5",  "home": "Leeds United",            "away": "Brighton & Hove Albion",  "date": "2026-05-17", "week": 37, "played": False},
        {"id": "epl_6",  "home": "Wolverhampton Wanderers", "away": "Fulham",                  "date": "2026-05-17", "week": 37, "played": False},
        {"id": "epl_7",  "home": "Newcastle United",        "away": "West Ham United",         "date": "2026-05-17", "week": 37, "played": False},
        {"id": "epl_8",  "home": "Arsenal",                 "away": "Burnley",                 "date": "2026-05-18", "week": 37, "played": False},
        {"id": "epl_9",  "home": "AFC Bournemouth",         "away": "Manchester City",         "date": "2026-05-19", "week": 37, "played": False},
        {"id": "epl_10", "home": "Chelsea",                 "away": "Tottenham Hotspur",       "date": "2026-05-19", "week": 37, "played": False},
    ]
    return {"standings": standings, "fixtures": fixtures}


def _ipl_fallback():
    standings = [
        {"position": 1, "team": "Mumbai Indians",       "played": 10, "won": 7, "lost": 3, "nr": 0, "nrr": 0.842,  "points": 14},
        {"position": 2, "team": "Kolkata Knight Riders","played": 10, "won": 7, "lost": 3, "nr": 0, "nrr": 0.631,  "points": 14},
        {"position": 3, "team": "Royal Challengers",    "played": 10, "won": 6, "lost": 3, "nr": 1, "nrr": 0.512,  "points": 13},
        {"position": 4, "team": "Sunrisers Hyderabad",  "played": 10, "won": 6, "lost": 4, "nr": 0, "nrr": 0.394,  "points": 12},
        {"position": 5, "team": "Delhi Capitals",       "played": 10, "won": 5, "lost": 5, "nr": 0, "nrr": 0.185,  "points": 10},
        {"position": 6, "team": "Rajasthan Royals",     "played": 10, "won": 5, "lost": 5, "nr": 0, "nrr": -0.074, "points": 10},
        {"position": 7, "team": "Chennai Super Kings",  "played": 10, "won": 4, "lost": 6, "nr": 0, "nrr": -0.219, "points": 8},
        {"position": 8, "team": "Punjab Kings",         "played": 10, "won": 4, "lost": 6, "nr": 0, "nrr": -0.387, "points": 8},
        {"position": 9, "team": "Gujarat Titans",       "played": 10, "won": 3, "lost": 7, "nr": 0, "nrr": -0.612, "points": 6},
        {"position": 10,"team": "Lucknow Super Giants", "played": 10, "won": 2, "lost": 8, "nr": 0, "nrr": -1.272, "points": 4},
    ]
    fixtures = [
        {"id": "ipl_0",  "team1": "Mumbai Indians",        "team2": "Chennai Super Kings",  "date": "2025-04-10", "venue": "Wankhede", "played": False},
        {"id": "ipl_1",  "team1": "Kolkata Knight Riders", "team2": "Delhi Capitals",        "date": "2025-04-11", "venue": "Eden Gardens", "played": False},
        {"id": "ipl_2",  "team1": "Royal Challengers",     "team2": "Sunrisers Hyderabad",  "date": "2025-04-12", "venue": "Chinnaswamy", "played": False},
        {"id": "ipl_3",  "team1": "Rajasthan Royals",      "team2": "Punjab Kings",          "date": "2025-04-13", "venue": "Sawai Mansingh", "played": False},
        {"id": "ipl_4",  "team1": "Gujarat Titans",        "team2": "Lucknow Super Giants",  "date": "2025-04-14", "venue": "Narendra Modi", "played": False},
        {"id": "ipl_5",  "team1": "Chennai Super Kings",   "team2": "Rajasthan Royals",      "date": "2025-04-15", "venue": "Chepauk", "played": False},
        {"id": "ipl_6",  "team1": "Delhi Capitals",        "team2": "Mumbai Indians",        "date": "2025-04-16", "venue": "Arun Jaitley", "played": False},
        {"id": "ipl_7",  "team1": "Sunrisers Hyderabad",   "team2": "Kolkata Knight Riders", "date": "2025-04-17", "venue": "Rajiv Gandhi", "played": False},
        {"id": "ipl_8",  "team1": "Punjab Kings",          "team2": "Gujarat Titans",        "date": "2025-04-18", "venue": "Dharamsala", "played": False},
        {"id": "ipl_9",  "team1": "Lucknow Super Giants",  "team2": "Royal Challengers",     "date": "2025-04-19", "venue": "Bharat Ratna Atal", "played": False},
        {"id": "ipl_10", "team1": "Mumbai Indians",        "team2": "Sunrisers Hyderabad",   "date": "2025-04-21", "venue": "Wankhede", "played": False},
        {"id": "ipl_11", "team1": "Royal Challengers",     "team2": "Kolkata Knight Riders", "date": "2025-04-22", "venue": "Chinnaswamy", "played": False},
        {"id": "ipl_12", "team1": "Chennai Super Kings",   "team2": "Delhi Capitals",        "date": "2025-04-23", "venue": "Chepauk", "played": False},
        {"id": "ipl_13", "team1": "Rajasthan Royals",      "team2": "Gujarat Titans",        "date": "2025-04-24", "venue": "Sawai Mansingh", "played": False},
        {"id": "ipl_14", "team1": "Kolkata Knight Riders", "team2": "Punjab Kings",          "date": "2025-04-25", "venue": "Eden Gardens", "played": False},
        {"id": "ipl_15", "team1": "Mumbai Indians",        "team2": "Rajasthan Royals",      "date": "2025-04-27", "venue": "Wankhede", "played": False},
        {"id": "ipl_16", "team1": "Sunrisers Hyderabad",   "team2": "Chennai Super Kings",   "date": "2025-04-28", "venue": "Rajiv Gandhi", "played": False},
        {"id": "ipl_17", "team1": "Delhi Capitals",        "team2": "Royal Challengers",     "date": "2025-04-29", "venue": "Arun Jaitley", "played": False},
        {"id": "ipl_18", "team1": "Gujarat Titans",        "team2": "Kolkata Knight Riders", "date": "2025-04-30", "venue": "Narendra Modi", "played": False},
        {"id": "ipl_19", "team1": "Punjab Kings",          "team2": "Lucknow Super Giants",  "date": "2025-05-01", "venue": "Dharamsala", "played": False},
        {"id": "ipl_20", "team1": "Mumbai Indians",        "team2": "Royal Challengers",     "date": "2025-05-03", "venue": "Wankhede", "played": False},
        {"id": "ipl_21", "team1": "Kolkata Knight Riders", "team2": "Chennai Super Kings",   "date": "2025-05-04", "venue": "Eden Gardens", "played": False},
        {"id": "ipl_22", "team1": "Sunrisers Hyderabad",   "team2": "Delhi Capitals",        "date": "2025-05-05", "venue": "Rajiv Gandhi", "played": False},
        {"id": "ipl_23", "team1": "Rajasthan Royals",      "team2": "Lucknow Super Giants",  "date": "2025-05-06", "venue": "Sawai Mansingh", "played": False},
        {"id": "ipl_24", "team1": "Gujarat Titans",        "team2": "Punjab Kings",          "date": "2025-05-07", "venue": "Narendra Modi", "played": False},
    ]
    return {"standings": standings, "fixtures": fixtures}


def _f1_fallback():
    # F1 2026 season, after Round 4 (Bahrain)
    standings = [
        {"position": 1,  "driver": "Kimi Antonelli",    "team": "Mercedes",        "points": 100, "wins": 3, "form": [], "constructor_pos": 1},
        {"position": 2,  "driver": "George Russell",    "team": "Mercedes",        "points": 80,  "wins": 1, "form": [], "constructor_pos": 1},
        {"position": 3,  "driver": "Charles Leclerc",   "team": "Ferrari",         "points": 59,  "wins": 0, "form": [], "constructor_pos": 2},
        {"position": 4,  "driver": "Lando Norris",      "team": "McLaren",         "points": 51,  "wins": 0, "form": [], "constructor_pos": 3},
        {"position": 5,  "driver": "Lewis Hamilton",    "team": "Ferrari",         "points": 51,  "wins": 0, "form": [], "constructor_pos": 2},
        {"position": 6,  "driver": "Oscar Piastri",     "team": "McLaren",         "points": 43,  "wins": 0, "form": [], "constructor_pos": 3},
        {"position": 7,  "driver": "Max Verstappen",    "team": "Red Bull",        "points": 26,  "wins": 0, "form": [], "constructor_pos": 4},
        {"position": 8,  "driver": "Oliver Bearman",    "team": "Haas F1 Team",    "points": 17,  "wins": 0, "form": [], "constructor_pos": 5},
        {"position": 9,  "driver": "Pierre Gasly",      "team": "Alpine",          "points": 16,  "wins": 0, "form": [], "constructor_pos": 6},
        {"position": 10, "driver": "Liam Lawson",       "team": "Red Bull",        "points": 10,  "wins": 0, "form": [], "constructor_pos": 4},
        {"position": 11, "driver": "Nico Hulkenberg",   "team": "Sauber",          "points": 9,   "wins": 0, "form": [], "constructor_pos": 9},
        {"position": 12, "driver": "Carlos Sainz",      "team": "Williams",        "points": 9,   "wins": 0, "form": [], "constructor_pos": 7},
        {"position": 13, "driver": "Lance Stroll",      "team": "Aston Martin",    "points": 6,   "wins": 0, "form": [], "constructor_pos": 8},
        {"position": 14, "driver": "Esteban Ocon",      "team": "Haas F1 Team",    "points": 4,   "wins": 0, "form": [], "constructor_pos": 5},
        {"position": 15, "driver": "Fernando Alonso",   "team": "Aston Martin",    "points": 4,   "wins": 0, "form": [], "constructor_pos": 8},
        {"position": 16, "driver": "Alexander Albon",   "team": "Williams",        "points": 2,   "wins": 0, "form": [], "constructor_pos": 7},
        {"position": 17, "driver": "Yuki Tsunoda",      "team": "RB",              "points": 2,   "wins": 0, "form": [], "constructor_pos": 10},
        {"position": 18, "driver": "Franco Colapinto",  "team": "Alpine",          "points": 1,   "wins": 0, "form": [], "constructor_pos": 6},
        {"position": 19, "driver": "Isack Hadjar",      "team": "RB",              "points": 0,   "wins": 0, "form": [], "constructor_pos": 10},
        {"position": 20, "driver": "Gabriel Bortoleto", "team": "Sauber",          "points": 0,   "wins": 0, "form": [], "constructor_pos": 9},
    ]
    fixtures = [
        {"id": "f1_5", "round": 5,  "name": "Canadian Grand Prix",    "circuit": "Circuit Gilles Villeneuve",         "date": "2026-05-24", "played": False},
        {"id": "f1_6", "round": 6,  "name": "Monaco Grand Prix",      "circuit": "Circuit de Monaco",                 "date": "2026-06-07", "played": False},
        {"id": "f1_7", "round": 7,  "name": "Barcelona Grand Prix",   "circuit": "Circuit de Barcelona-Catalunya",    "date": "2026-06-14", "played": False},
        {"id": "f1_8", "round": 8,  "name": "Austrian Grand Prix",    "circuit": "Red Bull Ring",                     "date": "2026-06-28", "played": False},
        {"id": "f1_9", "round": 9,  "name": "British Grand Prix",     "circuit": "Silverstone Circuit",               "date": "2026-07-05", "played": False},
        {"id": "f1_10", "round": 10, "name": "Belgian Grand Prix",     "circuit": "Circuit de Spa-Francorchamps",      "date": "2026-07-19", "played": False},
        {"id": "f1_11", "round": 11, "name": "Hungarian Grand Prix",   "circuit": "Hungaroring",                       "date": "2026-07-26", "played": False},
        {"id": "f1_12", "round": 12, "name": "Dutch Grand Prix",       "circuit": "Circuit Park Zandvoort",            "date": "2026-08-23", "played": False},
        {"id": "f1_13", "round": 13, "name": "Italian Grand Prix",     "circuit": "Autodromo Nazionale di Monza",      "date": "2026-09-06", "played": False},
        {"id": "f1_14", "round": 14, "name": "Spanish Grand Prix",     "circuit": "Madring",                           "date": "2026-09-13", "played": False},
        {"id": "f1_15", "round": 15, "name": "Azerbaijan Grand Prix",  "circuit": "Baku City Circuit",                 "date": "2026-09-26", "played": False},
        {"id": "f1_16", "round": 16, "name": "Singapore Grand Prix",   "circuit": "Marina Bay Street Circuit",         "date": "2026-10-11", "played": False},
        {"id": "f1_17", "round": 17, "name": "United States Grand Prix","circuit": "Circuit of the Americas",          "date": "2026-10-25", "played": False},
        {"id": "f1_18", "round": 18, "name": "Mexico City Grand Prix", "circuit": "Autodromo Hermanos Rodriguez",      "date": "2026-11-01", "played": False},
        {"id": "f1_19", "round": 19, "name": "Brazilian Grand Prix",   "circuit": "Autodromo Jose Carlos Pace",        "date": "2026-11-08", "played": False},
        {"id": "f1_20", "round": 20, "name": "Las Vegas Grand Prix",   "circuit": "Las Vegas Strip Street Circuit",    "date": "2026-11-22", "played": False},
        {"id": "f1_21", "round": 21, "name": "Qatar Grand Prix",       "circuit": "Losail International Circuit",      "date": "2026-11-29", "played": False},
        {"id": "f1_22", "round": 22, "name": "Abu Dhabi Grand Prix",   "circuit": "Yas Marina Circuit",                "date": "2026-12-06", "played": False},
    ]
    return {"standings": standings, "fixtures": fixtures}
