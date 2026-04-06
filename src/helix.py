"""
Twitch Helix API Client
Fetches live streams and game data from Twitch
"""
import requests
import logging
from config import Config

logger = logging.getLogger(__name__)


class TwitchHelix:
    def __init__(self):
        """Initialize Twitch Helix API client"""
        self.base_url = "https://api.twitch.tv/helix"
        self.headers = {
            'Client-ID': Config.CLIENT_ID if hasattr(Config, 'CLIENT_ID') else '',
            'Authorization': f'Bearer {Config.HELIX_TOKEN}' if hasattr(Config, 'HELIX_TOKEN') else ''
        }
    
    def get_live_streams(self, game_id=None, limit=50):
        """
        Fetch live streams from Twitch API
        
        Args:
            game_id: Filter by game ID (None for all games)
            limit: Number of streams to fetch (max 100)
        
        Returns:
            List of stream dicts
        """
        # Check if we have valid credentials
        if not Config.CLIENT_ID or Config.CLIENT_ID == 'your_client_id_here':
            logger.info("No valid Twitch API credentials - using mock data")
            return self._get_mock_streams()
        
        try:
            params = {'first': min(limit, 100)}
            
            # Add game filter if specified (skip 'all')
            if game_id and game_id != 'all':
                params['game_id'] = game_id
            
            response = requests.get(
                f"{self.base_url}/streams",
                headers=self.headers,
                params=params,
                timeout=10
            )
            
            if response.status_code == 200:
                data = response.json().get('data', [])
                logger.info(f"Fetched {len(data)} live streams from Twitch API")
                return [self._format_stream(s) for s in data]
            elif response.status_code == 401:
                logger.warning("Twitch API: Unauthorized (invalid token)")
                return self._get_mock_streams()
            else:
                logger.warning(f"Twitch API returned {response.status_code}")
                return self._get_mock_streams()
        
        except requests.exceptions.Timeout:
            logger.error("Twitch API request timed out")
            return self._get_mock_streams()
        except Exception as e:
            logger.error(f"Twitch API error: {e}")
            return self._get_mock_streams()
    
    def get_top_games(self, limit=20):
        """
        Fetch top games from Twitch API
        
        Returns:
            List of game options for dropdown
        """
        if not Config.CLIENT_ID or Config.CLIENT_ID == 'your_client_id_here':
            return self._get_mock_games()
        
        try:
            response = requests.get(
                f"{self.base_url}/games/top",
                headers=self.headers,
                params={'first': limit},
                timeout=10
            )
            
            if response.status_code == 200:
                data = response.json().get('data', [])
                games = [{'label': 'All Games', 'value': 'all'}]
                games.extend([
                    {'label': g['name'], 'value': g['id']}
                    for g in data
                ])
                return games
            else:
                logger.warning(f"Failed to fetch games: {response.status_code}")
                return self._get_mock_games()
        
        except Exception as e:
            logger.error(f"Error fetching games: {e}")
            return self._get_mock_games()
    
    def get_stream_info(self, channel_name):
        """Get live stream info for a specific channel"""
        
        # Validate credentials
        if not Config.CLIENT_ID or not Config.HELIX_TOKEN:
            logger.info("No valid Twitch API credentials for get_stream_info")
            return None
        
        try:
            response = requests.get(
                f"{self.base_url}/streams",
                headers=self.headers,
                params={'user_login': channel_name},
                timeout=5
            )
            response.raise_for_status()
            
            data = response.json().get('data', [])
            
            # Channel is offline
            if not data:
                return {
                    'viewer_count': 0,
                    'title': '',
                    'game_name': '',
                    'is_live': False
                }
            
            stream = data[0]
            return {
                'viewer_count': stream.get('viewer_count', 0),
                'title': stream.get('title', ''),
                'game_name': stream.get('game_name', ''),
                'is_live': True
            }
        
        except requests.exceptions.HTTPError as e:
            logger.warning(f"Twitch API HTTP error for {channel_name}: {e}")
            return None
        except Exception as e:
            logger.error(f"Failed to get stream info for {channel_name}: {e}")
            return None
    
    def _format_stream(self, stream_data):
        """Format raw API stream data into our format"""
        thumbnail = stream_data.get('thumbnail_url', '')
        if thumbnail:
            thumbnail = thumbnail.replace('{width}', '320').replace('{height}', '180')
        
        return {
            'channel': stream_data.get('user_login', ''),
            'display_name': stream_data.get('user_name', ''),
            'title': stream_data.get('title', 'No Title'),
            'game': stream_data.get('game_name', 'No Game'),
            'viewers': stream_data.get('viewer_count', 0),
            'thumbnail': thumbnail,
            'is_live': True
        }
    
    def _get_mock_streams(self):
        """
        Fallback mock data when API is unavailable
        Returns 20+ popular streams
        """
        logger.info("Using mock stream data")
        return [
            {'channel': 'kaicenat', 'display_name': 'Kai Cenat', 'title': 'Mafiathon Marathon', 'game': 'Just Chatting', 'viewers': 85000, 'thumbnail': ''},
            {'channel': 'xqc', 'display_name': 'xQc', 'title': 'GAMING WARLORD', 'game': 'Just Chatting', 'viewers': 60000, 'thumbnail': ''},
            {'channel': 'jynxzi', 'display_name': 'Jynxzi', 'title': 'Rainbow Six Siege Pro', 'game': "Tom Clancy's Rainbow Six Siege", 'viewers': 55000, 'thumbnail': ''},
            {'channel': 'caseoh_', 'display_name': 'CaseOh', 'title': 'High Stakes Gameplay', 'game': 'Minecraft', 'viewers': 50000, 'thumbnail': ''},
            {'channel': 'ibai', 'display_name': 'ibai', 'title': 'Kings League Info', 'game': 'Sports', 'viewers': 48000, 'thumbnail': ''},
            {'channel': 'shroud', 'display_name': 'Shroud', 'title': 'FPS Legend', 'game': 'Valorant', 'viewers': 40000, 'thumbnail': ''},
            {'channel': 'hasanabi', 'display_name': 'HasanAbi', 'title': 'News & Coverage', 'game': 'Just Chatting', 'viewers': 35000, 'thumbnail': ''},
            {'channel': 'tarik', 'display_name': 'tarik', 'title': 'VCT Watch Party', 'game': 'Valorant', 'viewers': 32000, 'thumbnail': ''},
            {'channel': 'summit1g', 'display_name': 'summit1g', 'title': 'Escape From Tarkov', 'game': 'Escape from Tarkov', 'viewers': 30000, 'thumbnail': ''},
            {'channel': 'kyedae', 'display_name': 'Kyedae', 'title': 'Ranked Grind', 'game': 'Valorant', 'viewers': 28000, 'thumbnail': ''},
            {'channel': 'tenz', 'display_name': 'TenZ', 'title': 'Clicking Heads', 'game': 'Valorant', 'viewers': 27000, 'thumbnail': ''},
            {'channel': 'clix', 'display_name': 'Clix', 'title': 'Fortnite Tourney', 'game': 'Fortnite', 'viewers': 25000, 'thumbnail': ''},
            {'channel': 'mongraal', 'display_name': 'Mongraal', 'title': 'EU Practice', 'game': 'Fortnite', 'viewers': 24000, 'thumbnail': ''},
            {'channel': 'lirik', 'display_name': 'LIRIK', 'title': 'Variety Friday', 'game': 'Street Fighter 6', 'viewers': 22000, 'thumbnail': ''},
            {'channel': 'sodapoppin', 'display_name': 'Sodapoppin', 'title': 'Merchant Life', 'game': 'World of Warcraft', 'viewers': 21000, 'thumbnail': ''},
            {'channel': 'mizkif', 'display_name': 'Mizkif', 'title': 'OTK Gameday', 'game': 'Just Chatting', 'viewers': 20000, 'thumbnail': ''},
            {'channel': 'symfuhny', 'display_name': 'Symfuhny', 'title': 'Warzone Nuke', 'game': 'Call of Duty: Warzone', 'viewers': 18000, 'thumbnail': ''},
            {'channel': 'pokimane', 'display_name': 'Pokimane', 'title': 'Chill Vibes', 'game': 'Just Chatting', 'viewers': 17000, 'thumbnail': ''},
            {'channel': 'moistcr1tikal', 'display_name': 'moistcr1tikal', 'title': 'Moist Esports', 'game': 'Rocket League', 'viewers': 16000, 'thumbnail': ''},
            {'channel': 'cdawgva', 'display_name': 'CDawgVA', 'title': 'Cycleathon', 'game': 'Travel & Outdoors', 'viewers': 15000, 'thumbnail': ''},
            {'channel': 'ninja', 'display_name': 'Ninja', 'title': 'Fortnite King', 'game': 'Fortnite', 'viewers': 14000, 'thumbnail': ''},
            {'channel': 'nickmercs', 'display_name': 'NICKMERCS', 'title': 'Controller God', 'game': 'Call of Duty', 'viewers': 13000, 'thumbnail': ''},
        ]
    
    def _get_mock_games(self):
        """Fallback mock game list"""
        return [
            {'label': 'All Games', 'value': 'all'},
            {'label': 'Just Chatting', 'value': '509658'},
            {'label': 'Valorant', 'value': '516575'},
            {'label': 'League of Legends', 'value': '21779'},
            {'label': 'Fortnite', 'value': '33214'},
            {'label': 'Minecraft', 'value': '27471'},
            {'label': 'Counter-Strike', 'value': '32399'},
            {'label': 'Grand Theft Auto V', 'value': '32982'},
            {'label': 'Dota 2', 'value': '29595'},
            {'label': 'Apex Legends', 'value': '511224'}
        ]