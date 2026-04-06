"""
analysis.py - Sentiment Analysis (Updated to use TwitchSentimentEngine)
"""

from power_features import TwitchSentimentEngine

class Analyzer:
    """Wrapper for backward compatibility with existing code."""
    
    def __init__(self):
        self.engine = TwitchSentimentEngine()
    
    def get_sentiment(self, text: str) -> float:
        """
        Get sentiment score for text.
        
        Args:
            text: Message text
        
        Returns:
            Compound sentiment score [-1, 1]
        """
        result = self.engine.analyze_message(text)
        return result['compound']