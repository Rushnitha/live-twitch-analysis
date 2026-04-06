"""
Simple SQLite persistence for clips and incidents.
"""

import sqlite3
import json
import logging
from pathlib import Path
from contextlib import contextmanager

logger = logging.getLogger(__name__)


class PersistenceLayer:
    """SQLite storage for clips and incidents"""
    
    def __init__(self, db_path="data/stream_analytics.db"):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
    
    @contextmanager
    def get_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()
    
    def _init_db(self):
        """Create tables"""
        with self.get_db() as conn:
            # Clips table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS clips (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    stream_id TEXT NOT NULL,
                    event_epoch REAL NOT NULL,
                    stream_offset REAL NOT NULL,
                    duration INTEGER NOT NULL,
                    velocity REAL NOT NULL,
                    sentiment REAL NOT NULL,
                    reason TEXT NOT NULL,
                    clip_data TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Incidents table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS incidents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    stream_id TEXT NOT NULL,
                    incident_epoch REAL NOT NULL,
                    stream_offset REAL NOT NULL,
                    severity TEXT NOT NULL,
                    trigger_type TEXT NOT NULL,
                    sentiment REAL NOT NULL,
                    velocity REAL NOT NULL,
                    resolved BOOLEAN DEFAULT 0,
                    incident_data TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            conn.commit()
        
        logger.info(f"Database initialized: {self.db_path}")
    
    def save_clip(self, stream_id, clip_data):
        """Save clip to database"""
        try:
            with self.get_db() as conn:
                conn.execute("""
                    INSERT INTO clips 
                    (stream_id, event_epoch, stream_offset, duration, velocity, sentiment, reason, clip_data)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    stream_id,
                    clip_data['event_epoch'],
                    clip_data['stream_offset_seconds'],
                    clip_data['duration'],
                    clip_data['velocity'],
                    clip_data['sentiment'],
                    clip_data['reason'],
                    json.dumps(clip_data)
                ))
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Failed to save clip: {e}")
            return False
    
    def save_incident(self, stream_id, incident_data):
        """Save incident to database"""
        try:
            with self.get_db() as conn:
                conn.execute("""
                    INSERT INTO incidents 
                    (stream_id, incident_epoch, stream_offset, severity, trigger_type, sentiment, velocity, incident_data)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    stream_id,
                    incident_data['incident_epoch'],
                    incident_data['stream_offset_seconds'],
                    incident_data['severity'],
                    incident_data['trigger_type'],
                    incident_data['sentiment'],
                    incident_data['velocity'],
                    json.dumps(incident_data)
                ))
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Failed to save incident: {e}")
            return False
    
    def get_clips(self, stream_id, limit=50):
        """Get clips for a stream"""
        with self.get_db() as conn:
            rows = conn.execute("""
                SELECT * FROM clips 
                WHERE stream_id = ? 
                ORDER BY event_epoch DESC 
                LIMIT ?
            """, (stream_id, limit)).fetchall()
            return [dict(row) for row in rows]
    
    def get_incidents(self, stream_id, limit=50):
        """Get incidents for a stream"""
        with self.get_db() as conn:
            rows = conn.execute("""
                SELECT * FROM incidents 
                WHERE stream_id = ? 
                ORDER BY incident_epoch DESC 
                LIMIT ?
            """, (stream_id, limit)).fetchall()
            return [dict(row) for row in rows]