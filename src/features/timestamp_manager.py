"""
Timestamp management for stream events.
Handles both absolute (epoch) and relative (stream offset) timestamps.
"""

import time
from datetime import datetime


class StreamTimestamp:
    """Manages timestamps for a single stream session"""
    
    def __init__(self, stream_start_epoch: float):
        """
        Args:
            stream_start_epoch: Unix epoch when stream started
        """
        self.stream_start_epoch = stream_start_epoch
    
    def get_offset(self, current_epoch: float) -> float:
        """Get seconds since stream start"""
        return current_epoch - self.stream_start_epoch
    
    def format_offset(self, offset_seconds: float) -> str:
        """Format as HH:MM:SS"""
        hours = int(offset_seconds // 3600)
        minutes = int((offset_seconds % 3600) // 60)
        seconds = int(offset_seconds % 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    
    def format_twitch_offset(self, offset_seconds: float) -> str:
        """Format for Twitch API: 1h23m45s"""
        hours = int(offset_seconds // 3600)
        minutes = int((offset_seconds % 3600) // 60)
        seconds = int(offset_seconds % 60)
        return f"{hours}h{minutes}m{seconds}s"


class ClipEvent:
    """Represents a detected clip with proper timestamps"""
    
    def __init__(self, stream_start_epoch, event_epoch, duration, 
                 velocity, sentiment, reason):
        self.stream_start_epoch = stream_start_epoch
        self.event_epoch = event_epoch
        self.stream_offset = event_epoch - stream_start_epoch
        self.duration = duration
        self.velocity = velocity
        self.sentiment = sentiment
        self.reason = reason
        
        # Clip boundaries (10s buffer)
        self.clip_start_offset = max(0, self.stream_offset - 10)
        self.clip_end_offset = self.stream_offset + duration + 10
    
    def to_dict(self):
        timer = StreamTimestamp(self.stream_start_epoch)
        return {
            'event_epoch': self.event_epoch,
            'event_datetime': datetime.fromtimestamp(self.event_epoch).isoformat(),
            'stream_offset_seconds': round(self.stream_offset, 2),
            'stream_offset_formatted': timer.format_offset(self.stream_offset),
            'clip_start_offset': round(self.clip_start_offset, 2),
            'clip_end_offset': round(self.clip_end_offset, 2),
            'twitch_offset': timer.format_twitch_offset(self.stream_offset),
            'duration': self.duration,
            'velocity': round(self.velocity, 2),
            'sentiment': round(self.sentiment, 3),
            'reason': self.reason
        }


class SafetyIncident:
    """Represents a brand safety incident with timestamps"""
    
    def __init__(self, stream_start_epoch, incident_epoch, severity,
                 trigger_type, sentiment, velocity, toxic_keywords):
        self.stream_start_epoch = stream_start_epoch
        self.incident_epoch = incident_epoch
        self.stream_offset = incident_epoch - stream_start_epoch
        self.severity = severity
        self.trigger_type = trigger_type
        self.sentiment = sentiment
        self.velocity = velocity
        self.toxic_keywords = toxic_keywords
        self.resolved = False
        self.resolution_epoch = None
    
    def resolve(self, resolution_epoch):
        self.resolved = True
        self.resolution_epoch = resolution_epoch
    
    def to_dict(self):
        timer = StreamTimestamp(self.stream_start_epoch)
        return {
            'incident_epoch': self.incident_epoch,
            'incident_datetime': datetime.fromtimestamp(self.incident_epoch).isoformat(),
            'stream_offset_seconds': round(self.stream_offset, 2),
            'stream_offset_formatted': timer.format_offset(self.stream_offset),
            'severity': self.severity.value if hasattr(self.severity, 'value') else self.severity,
            'trigger_type': self.trigger_type,
            'sentiment': round(self.sentiment, 3),
            'velocity': round(self.velocity, 2),
            'toxic_keywords_count': len(self.toxic_keywords),
            'resolved': self.resolved
        }