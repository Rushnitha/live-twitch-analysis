"""
Sliding Window Aggregator for Real-Time Chat Metrics
Maintains time-based window for velocity and sentiment calculations
"""
from collections import deque
from datetime import datetime, timezone, timedelta
import statistics

class SlidingWindowAggregator:
    """
    Maintains a time-based sliding window of messages to calculate
    real-time velocity and sentiment trends accurately.
    """
    def __init__(self, window_seconds=10):
        self.window_seconds = window_seconds
        self.data = deque()  # Stores dicts: {'ts': datetime, 'sentiment': float}
        self.last_avg_sentiment = 0.0
    
    def add(self, item):
        """
        Add a new data point and immediately prune old data.
        item: dict containing 'timestamp' (float) and 'sentiment' (float)
        """
        # Ensure timestamp is UTC-aware datetime
        ts = item.get('timestamp')
        if isinstance(ts, (int, float)):
            ts = datetime.fromtimestamp(ts, timezone.utc)
        
        self.data.append({
            'ts': ts,
            'sentiment': item.get('sentiment', 0.0)
        })
        
        # Prune on insert to prevent unbounded growth during high volume
        self._prune()
    
    def _prune(self):
        """Remove items older than the window duration."""
        if not self.data:
            return
        
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(seconds=self.window_seconds)
        
        while self.data and self.data[0]['ts'] < cutoff:
            self.data.popleft()
    
    def clear(self):
        """Reset the aggregator state."""
        self.data.clear()
        self.last_avg_sentiment = 0.0
    
    def compute_metrics(self):
        """Calculate metrics based on current window."""
        self._prune()
        
        count = len(self.data)
        
        # Velocity: Messages per second over the window
        velocity = count / self.window_seconds if self.window_seconds > 0 else 0
        
        # Calculate Average Sentiment
        if count > 0:
            sentiments = [d['sentiment'] for d in self.data]
            avg_sentiment = statistics.mean(sentiments)
            self.last_avg_sentiment = avg_sentiment  # Carry forward
        else:
            # Bias Correction: Hold last known sentiment instead of dropping to 0
            avg_sentiment = self.last_avg_sentiment
        
        # Determine State Label
        state = "✓ Normal"
        if velocity > 5.0:  # >5 msg/sec is busy
            if avg_sentiment > 0.3:
                state = "🔥 HYPE TRAIN"
            elif avg_sentiment < -0.3:
                state = "⚠️ TOXIC SPIKE"
            else:
                state = "🚀 High Traffic"
        elif avg_sentiment > 0.5:
            state = "💚 Positive Vibes"
        elif avg_sentiment < -0.5:
            state = "⚠️ Negative"
        
        return {
            'velocity': velocity,
            'avg_sentiment': avg_sentiment,
            'message_count': count,
            'state': state
        }