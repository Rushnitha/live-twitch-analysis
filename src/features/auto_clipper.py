"""
Auto-clipper: Detects viral moments in real-time.
"""

import time
import logging
from collections import deque
from .timestamp_manager import ClipEvent

logger = logging.getLogger(__name__)


class AutoClipper:
    """
    Detects viral moments and generates clip markers.
    
    Detection Rules:
    1. HYPE SPIKE: velocity >8 msg/s + sentiment >0.4 + duration >15s
    2. CONTROVERSY: velocity >6 msg/s + sentiment <-0.5 + duration >10s
    3. SUSTAINED HYPE: velocity >5 msg/s + duration >30s
    """
    
    def __init__(self, stream_start_epoch,
                 hype_velocity=8.0,
                 hype_sentiment=0.4,
                 hype_duration=15,
                 cooldown_seconds=60):
        self.stream_start_epoch = stream_start_epoch
        self.hype_velocity = hype_velocity
        self.hype_sentiment = hype_sentiment
        self.hype_duration = hype_duration
        self.cooldown = cooldown_seconds
        
        self.detected_clips = []
        self.current_event = None
        self.event_start_time = None
        self.last_clip_time = 0
        
        logger.info(f"AutoClipper initialized (threshold={hype_velocity} msg/s)")
    
    def process_metrics(self, velocity, sentiment, current_epoch):
        """
        Process metrics and detect clips.
        Returns ClipEvent if detected, None otherwise.
        """
        # Cooldown check
        if current_epoch - self.last_clip_time < self.cooldown:
            return None
        
        # HYPE SPIKE detection
        if velocity >= self.hype_velocity and sentiment >= self.hype_sentiment:
            return self._handle_event(
                velocity, sentiment, current_epoch,
                "hype_spike", self.hype_duration
            )
        
        # CONTROVERSY detection
        elif velocity >= 6.0 and sentiment <= -0.5:
            return self._handle_event(
                velocity, sentiment, current_epoch,
                "controversy_spike", 10
            )
        
        # SUSTAINED HYPE detection
        elif velocity >= 5.0 and sentiment >= 0.3:
            return self._handle_event(
                velocity, sentiment, current_epoch,
                "sustained_hype", 30
            )
        
        # Event ended
        else:
            if self.current_event:
                clip = self._finalize_event(current_epoch)
                self.current_event = None
                self.event_start_time = None
                return clip
        
        return None
    
    def _handle_event(self, velocity, sentiment, current_epoch, reason, min_duration):
        """Track ongoing event"""
        if not self.current_event:
            # Start new event
            self.current_event = {
                'velocity': velocity,
                'sentiment': sentiment,
                'reason': reason,
                'min_duration': min_duration
            }
            self.event_start_time = current_epoch
            return None
        
        # Check duration
        duration = current_epoch - self.event_start_time
        if duration >= self.current_event['min_duration']:
            clip = ClipEvent(
                stream_start_epoch=self.stream_start_epoch,
                event_epoch=self.event_start_time,
                duration=int(duration),
                velocity=velocity,
                sentiment=sentiment,
                reason=reason
            )
            
            self.detected_clips.append(clip)
            self.last_clip_time = current_epoch
            self.current_event = None
            self.event_start_time = None
            
            logger.info(f"✂️ CLIP: {reason} (duration={duration:.0f}s)")
            return clip
        
        return None
    
    def _finalize_event(self, current_epoch):
        """Finalize event if min duration met"""
        if not self.event_start_time:
            return None
        
        duration = current_epoch - self.event_start_time
        if duration >= self.current_event['min_duration']:
            clip = ClipEvent(
                stream_start_epoch=self.stream_start_epoch,
                event_epoch=self.event_start_time,
                duration=int(duration),
                velocity=self.current_event['velocity'],
                sentiment=self.current_event['sentiment'],
                reason=self.current_event['reason']
            )
            
            self.detected_clips.append(clip)
            self.last_clip_time = current_epoch
            logger.info(f"✂️ CLIP FINALIZED: {clip.reason}")
            return clip
        
        return None
    
    def get_stats(self):
        """Get summary statistics"""
        if not self.detected_clips:
            return {
                'total_clips': 0,
                'hype_clips': 0,
                'controversy_clips': 0,
                'sustained_clips': 0
            }
        
        clips_by_type = {}
        for clip in self.detected_clips:
            clips_by_type[clip.reason] = clips_by_type.get(clip.reason, 0) + 1
        
        return {
            'total_clips': len(self.detected_clips),
            'hype_clips': clips_by_type.get('hype_spike', 0),
            'controversy_clips': clips_by_type.get('controversy_spike', 0),
            'sustained_clips': clips_by_type.get('sustained_hype', 0)
        }
    
    def get_all_clips(self):
        """Get all clips as dicts"""
        return [clip.to_dict() for clip in self.detected_clips]