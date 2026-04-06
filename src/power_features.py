import sqlite3
import logging
from typing import Dict, List, Optional
from datetime import datetime
from collections import deque
import statistics
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
from pathlib import Path  # ← ADDED

logger = logging.getLogger(__name__)

# ============================================================
# 1. DOMAIN-SPECIFIC NLP LAYER
# ============================================================
class TwitchSentimentEngine:
    def __init__(self):
        self.analyzer = SentimentIntensityAnalyzer()
        self._extend_lexicon()
    
    def _extend_lexicon(self) -> None:
        twitch_lexicon = {
            'PogChamp': 3.0, 'Pog': 2.5, 'POGGERS': 3.0, 'KEKW': 2.0, 'LUL': 1.5,
            'EZ': 1.5, 'GG': 2.0, 'W': 2.0, 'hype': 2.0, 'clutch': 2.5,
            'Sadge': -2.0, 'PepeHands': -2.0, 'FailFish': -1.5, 'ResidentSleeper': -2.0,
            'trash': -2.5, 'cringe': -2.0, 'L': -2.0, 'rigged': -2.5, 'throw': -2.0
        }
        self.analyzer.lexicon.update(twitch_lexicon)
    
    def analyze_message(self, text: str) -> Dict[str, float]:
        if not text or not text.strip():
            return {'compound': 0.0}
        return self.analyzer.polarity_scores(text)

# ============================================================
# 2. STREAM COACH EVENT LOGIC
# ============================================================
class StreamCoach:
    def __init__(self, hype_threshold=8.0, toxic_threshold=6.0):
        self.hype_threshold = hype_threshold
        self.toxic_threshold = toxic_threshold
        self.velocity_window = deque(maxlen=30)
        self.last_event_time = None
        self.cooldown = 60
    
    def analyze_stream_state(self, current_velocity, current_sentiment, timestamp=None):
        if timestamp is None: 
            timestamp = datetime.now()
        
        self.velocity_window.append(current_velocity)
        
        # Cooldown check
        if self.last_event_time and (timestamp - self.last_event_time).total_seconds() < self.cooldown:
            return self._normal_status(current_sentiment)
        
        # 1. HYPE TRAIN
        if current_velocity >= self.hype_threshold and current_sentiment >= 0.4:
            self.last_event_time = timestamp
            return {
                'status': '🔥 HYPE TRAIN ACTIVE',
                'recommendation': "Chat is moving fast! Remind them to follow/subscribe.",
                'priority': 'high'
            }
        
        # 2. TOXIC SPIKE (extreme negativity)
        if current_sentiment <= -0.5:
            self.last_event_time = timestamp
            return {
                'status': '☠️ TOXIC SPIKE',
                'recommendation': "High hostility detected. Consider Emote-Only mode.",
                'priority': 'critical'
            }
            
        # 3. MIXED SIGNALS (high volume + mild negativity) ← YOUR IMPROVEMENT
        if current_velocity >= self.toxic_threshold and -0.5 < current_sentiment < -0.1:
            self.last_event_time = timestamp
            return {
                'status': '⚠️ MIXED SIGNALS',
                'recommendation': "High engagement but negative tone. Address the controversy.",
                'priority': 'high'
            }
        
        # 4. DEAD AIR (low velocity for 30s)
        if len(self.velocity_window) >= 15:
            if statistics.mean(list(self.velocity_window)[-15:]) < 1.5:
                self.last_event_time = timestamp
                return {
                    'status': '💤 DEAD AIR',
                    'recommendation': "Stream is quiet. Ask a question or change topics!",
                    'priority': 'medium'
                }
        
        return self._normal_status(current_sentiment)
    
    def _normal_status(self, sentiment):
        if sentiment > 0.3:
            return {'status': '✓ Positive Vibes', 'recommendation': None, 'priority': 'low'}
        if sentiment < -0.3:
            return {'status': '⚠️ Negative Chat', 'recommendation': None, 'priority': 'low'}
        return {'status': '✓ Normal Activity', 'recommendation': None, 'priority': 'low'}

# ============================================================
# 3. PERSISTENCE LAYER
# ============================================================
class SessionLogger:
    def __init__(self, db_path="data/stream_sessions.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
    
    def _init_db(self):
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sessions 
                (id INTEGER PRIMARY KEY, 
                 streamer TEXT, 
                 start_time TEXT, 
                 duration INT, 
                 avg_sentiment REAL, 
                 total_msgs INT, 
                 unique_chatters INT)
            """)
    
    def log_session_summary(self, streamer, duration, avg_sentiment, total_msgs, unique_chatters):
        try:
            with sqlite3.connect(str(self.db_path)) as conn:
                conn.execute("""
                    INSERT INTO sessions 
                    (streamer, start_time, duration, avg_sentiment, total_msgs, unique_chatters) 
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (streamer, datetime.now().isoformat(), duration, avg_sentiment, total_msgs, unique_chatters))
            logger.info(f"Session logged for {streamer}")
        except Exception as e:
            logger.error(f"DB Error: {e}")