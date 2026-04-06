"""
Configuration Management for Twitch Live Analyzer
"""
import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

class Config:
    """Application configuration"""
    
    # ===== TWITCH IRC (Required for chat connection) =====
    TMI_TOKEN = os.getenv('TMI_TOKEN', 'oauth:your_token_here')
    
    # ===== TWITCH API (Optional - for live stream browsing) =====
    CLIENT_ID = os.getenv('CLIENT_ID', 'your_client_id_here')
    HELIX_TOKEN = os.getenv('HELIX_TOKEN', 'your_helix_token_here')
    
    # ===== TWITCH EMBED SETTINGS =====
    TWITCH_PARENTS = ['localhost', '127.0.0.1', 'localhost:8050']
    
    # ===== DATA SETTINGS =====
    HISTORY_LENGTH = int(os.getenv('HISTORY_LENGTH', '120'))  # Time series buffer size
    MAX_RECENT_MESSAGES = int(os.getenv('MAX_RECENT_MESSAGES', '50'))  # Chat feed size
    UPDATE_INTERVAL_MS = int(os.getenv('UPDATE_INTERVAL_MS', '1000'))  # Dashboard refresh rate
    
    # ===== ANALYSIS SETTINGS =====
    HYPE_THRESHOLD = float(os.getenv('HYPE_THRESHOLD', '0.6'))
    TOXIC_THRESHOLD = float(os.getenv('TOXIC_THRESHOLD', '0.5'))
    
    @classmethod
    def validate(cls):
        """Validate configuration and warn about missing credentials"""
        issues = []
        
        # Check IRC token
        if cls.TMI_TOKEN == 'oauth:your_token_here' or not cls.TMI_TOKEN:
            issues.append("⚠️  TMI_TOKEN not configured - chat connection will fail")
        
        # Check API credentials (optional)
        if cls.CLIENT_ID == 'your_client_id_here' or not cls.CLIENT_ID:
            issues.append("ℹ️  CLIENT_ID not set - using mock stream data")
        
        if cls.HELIX_TOKEN == 'your_helix_token_here' or not cls.HELIX_TOKEN:
            issues.append("ℹ️  HELIX_TOKEN not set - using mock stream data")
        
        if issues:
            print("=" * 60)
            print("CONFIGURATION STATUS:")
            for issue in issues:
                print(issue)
            print("=" * 60)
            print()
        else:
            print("✅ All configuration validated successfully")
    
    @classmethod
    def get_irc_token(cls):
        """Get IRC token for chat connection"""
        token = cls.TMI_TOKEN
        
        # Ensure oauth: prefix
        if token and not token.startswith('oauth:'):
            token = f'oauth:{token}'
        
        return token