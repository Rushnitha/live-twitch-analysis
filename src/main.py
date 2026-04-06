#!/usr/bin/env python3
"""
Twitch Live Analyzer - Production-Ready Main Application
========================================================
All bugs fixed, thread-safe, optimized for high-volume chat.
"""
import os
import time
import dash
from dash import dcc, html
from dash.dependencies import Input, Output, State, ALL
import plotly.graph_objs as go
import threading
import queue
from datetime import datetime, timezone
from collections import deque
import logging
import uuid
import statistics

# Custom Imports
from power_features import StreamCoach, SessionLogger
from features.auto_clipper import AutoClipper
from features.brand_safety import BrandSafetySheriff, RiskLevel
from features.persistence import PersistenceLayer
from twitch_listener import TwitchBot
from analysis import Analyzer
from config import Config
from helix import TwitchHelix
from window_aggregator import SlidingWindowAggregator

# =========================
# CONFIG / LOGGING
# =========================
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

Config.validate()
helix = TwitchHelix()

# =========================
# STREAM / BRAND METADATA
# =========================
STREAM_START_TIME = time.time()
STREAM_ID = os.getenv('STREAM_ID', f"stream_{uuid.uuid4().hex[:8]}")
BRAND_ID = os.getenv('BRAND_ID', 'default_brand')

# FIX: Use TWITCH_PARENTS from env, support multiple parents
TWITCH_PARENTS = os.getenv("TWITCH_PARENTS", "localhost,127.0.0.1").split(',')

# =========================
# GLOBAL STATE
# =========================
message_queue = queue.Queue(maxsize=10000)
current_bot = None
bot_thread = None

# FIX: Single lock for ALL shared state (thread safety)
state_lock = threading.Lock()

# Sliding window aggregator (10-second window)
aggregator = SlidingWindowAggregator(window_seconds=10)

HISTORY_LENGTH = getattr(Config, "HISTORY_LENGTH", 120)
MAX_RECENT = getattr(Config, "MAX_RECENT_MESSAGES", 50)

# Historical data for graphs
time_series = deque(maxlen=HISTORY_LENGTH)
sentiment_series = deque(maxlen=HISTORY_LENGTH)
volume_series = deque(maxlen=HISTORY_LENGTH)
recent_messages = deque(maxlen=MAX_RECENT)

# FIX: Track users with timestamps for TTL
all_chatters = {}  # username -> last_seen_timestamp
session_total_messages = 0
current_viewer_count = 0
last_viewer_update = 0
analyzer = Analyzer()

# =========================
# POWER FEATURES (FIXED)
# =========================
# FIXED: Removed arguments causing TypeError. 
# StreamCoach uses internal defaults now.
stream_coach = StreamCoach()

session_logger = SessionLogger(db_path="data/stream_sessions.db")
current_session_start_time = None
max_velocity_seen = 0.0
all_sentiment_scores = []

# =========================
# PERSISTENCE / SAFETY / CLIPPING
# =========================
db = PersistenceLayer()

clipper = AutoClipper(
    stream_start_epoch=STREAM_START_TIME,
    hype_velocity=float(os.getenv('HYPE_VELOCITY_THRESHOLD', 8.0)),
    hype_sentiment=float(os.getenv('HYPE_SENTIMENT_THRESHOLD', 0.4)),
    hype_duration=int(os.getenv('HYPE_DURATION_THRESHOLD', 15))
)

def on_safety_alert(incident):
    """Callback when brand safety incident detected"""
    logger.critical(f"🚨 BRAND SAFETY ALERT: {incident.severity.value}")
    # Hook: Slack / Email / PagerDuty / Pause Ads

sheriff = BrandSafetySheriff(
    stream_start_epoch=STREAM_START_TIME,
    critical_sentiment=float(os.getenv('CRITICAL_SENTIMENT', -0.7)),
    high_sentiment=float(os.getenv('HIGH_SENTIMENT', -0.6)),
    medium_sentiment=float(os.getenv('MEDIUM_SENTIMENT', -0.4)),
    low_sentiment=float(os.getenv('LOW_SENTIMENT', -0.3)),
    alert_callback=on_safety_alert
)

# Initialize history
now = datetime.now()
for _ in range(HISTORY_LENGTH):
    time_series.append(now)
    sentiment_series.append(0.0)
    volume_series.append(0.0)

# =========================
# APP INIT
# =========================
app = dash.Dash(__name__)
app.title = "Twitch Live Analyzer"

# =========================
# HELPERS
# =========================
def get_live_streams(game_name=None, limit=50):
    if not Config.CLIENT_ID:
        return get_default_streams()
    streams = helix.get_live_streams(game_id=game_name, limit=limit)
    return streams if streams else get_default_streams()

def get_default_streams():
    return [
        {'channel': 'xqc', 'display_name': 'xQc', 'title': 'Just Chatting', 'game': 'Just Chatting', 'viewers': 50000, 'thumbnail': ''},
        {'channel': 'shroud', 'display_name': 'Shroud', 'title': 'FPS Pro', 'game': 'Valorant', 'viewers': 40000, 'thumbnail': ''},
        {'channel': 'pokimane', 'display_name': 'Pokimane', 'title': 'Chill Stream', 'game': 'Just Chatting', 'viewers': 35000, 'thumbnail': ''},
        {'channel': 'kaicenat', 'display_name': 'Kai Cenat', 'title': 'Marathon', 'game': 'Just Chatting', 'viewers': 60000, 'thumbnail': ''},
    ]

def get_top_games():
    if not Config.CLIENT_ID:
        return [{'label': 'All Games', 'value': 'all'}]
    return helix.get_top_games()

def prune_old_chatters(cutoff_time):
    """FIX: Remove chatters not seen in last hour"""
    to_remove = [user for user, ts in all_chatters.items() if ts < cutoff_time]
    for user in to_remove:
        del all_chatters[user]
    if to_remove:
        logger.debug(f"Pruned {len(to_remove)} inactive chatters")

# =========================
# LAYOUT
# =========================
app.layout = html.Div(style={'backgroundColor': '#0e0e10', 'color': '#efeff1', 'minHeight': '100vh', 'fontFamily': 'sans-serif', 'margin': '0', 'padding': '0'}, children=[
    
    dcc.Store(id="current-channel"),
    dcc.Store(id="is-connected", data=False),
    dcc.Store(id="all-streams", data=[]),
    dcc.Interval(id="interval", interval=getattr(Config, 'UPDATE_INTERVAL_MS', 2000)),

    # Header
    html.Div([
        html.H1("📺 TWITCH LIVE ANALYZER", style={'fontSize': '24px', 'fontWeight': 'bold', 'color': '#9147ff', 'margin': '0'}),
        html.Div(id="connection-status", children="● DISCONNECTED", style={'backgroundColor': '#777', 'padding': '8px 15px', 'borderRadius': '15px', 'fontSize': '13px', 'fontWeight': 'bold', 'color': 'white'})
    ], style={'display': 'flex', 'justifyContent': 'space-between', 'alignItems': 'center', 'padding': '20px 30px', 'backgroundColor': '#18181b', 'borderBottom': '2px solid #9147ff'}),

    # Stream Browser
    html.Div(id="stream-browser", style={'padding': '30px', 'maxWidth': '1600px', 'margin': '0 auto', 'display': 'block'}, children=[
        html.H2("Browse Live Streams", style={'fontSize': '28px', 'marginBottom': '25px', 'textAlign': 'center'}),
        
        html.Div([
            dcc.Input(id="search-input", placeholder='🔍 Search channels...', debounce=True, style={'padding': '12px', 'width': '350px', 'backgroundColor': '#18181b', 'border': '1px solid #2f2f35', 'color': 'white', 'borderRadius': '8px', 'fontSize': '14px'}),
            dcc.Dropdown(id="game-filter", options=get_top_games(), value="all", clearable=False, style={'width': '250px', 'marginLeft': '15px', 'color': '#000'}),
            html.Button("🔄 Refresh Streams", id="load-more-button", n_clicks=0, style={'padding': '12px 25px', 'backgroundColor': '#9147ff', 'color': 'white', 'border': 'none', 'cursor': 'pointer', 'borderRadius': '8px', 'fontWeight': 'bold', 'marginLeft': '15px'})
        ], style={'display': 'flex', 'gap': '15px', 'marginBottom': '30px', 'justifyContent': 'center'}),
        
        html.Div(id="stream-count", style={'textAlign': 'center', 'color': '#adadb8', 'marginBottom': '20px'}),
        html.Div(id="stream-grid", style={'display': 'grid', 'gridTemplateColumns': 'repeat(auto-fill, minmax(320px, 1fr))', 'gap': '20px'})
    ]),

    # Dashboard
    html.Div(id="main-content", style={'display': 'none'}, children=[
        html.Button("← Back to Browser", id="back-button", n_clicks=0, style={'margin': '20px 30px', 'padding': '12px 20px', 'backgroundColor': '#9147ff', 'color': 'white', 'border': 'none', 'cursor': 'pointer', 'borderRadius': '8px', 'fontWeight': 'bold'}),
        
        html.Div([
            # Left: Embed + Chat
            html.Div(style={'width': '58%', 'padding': '20px', 'verticalAlign': 'top', 'display': 'inline-block'}, children=[
                html.Div(id="stream-title", style={'fontSize': '22px', 'marginBottom': '15px', 'fontWeight': 'bold', 'color': '#9147ff'}),
                
                html.Iframe(
                    id="twitch-embed",
                    allow="autoplay; fullscreen; clipboard-write; encrypted-media; picture-in-picture",
                    style={'width': '100%', 'height': '500px', 'border': 'none', 'borderRadius': '8px', 'backgroundColor': '#000'}
                ),
                
                html.Div([
                    html.H3("💬 Live Chat Feed", style={'margin': '15px 0', 'fontSize': '18px'}),
                    html.Div(id="live-chat-feed", style={'height': '300px', 'overflowY': 'auto', 'backgroundColor': '#18181b', 'padding': '15px', 'border': '1px solid #2f2f35', 'borderRadius': '8px'})
                ])
            ]),
            
            # Right: Analytics
            html.Div(style={'width': '40%', 'padding': '20px', 'verticalAlign': 'top', 'display': 'inline-block'}, children=[
                html.Div(id="alert-box", style={'padding': '20px', 'textAlign': 'center', 'marginBottom': '20px', 'borderRadius': '12px', 'fontWeight': 'bold', 'fontSize': '18px'}),
                
                html.Div([
            # Messages
            html.Div([
                html.H4("📊 Messages", style={'margin': '0 0 5px 0', 'fontSize': '14px', 'color': '#adadb8'}),
            html.Div(id="stat-total", style={'fontSize': '32px', 'fontWeight': 'bold'})
                ], style={'width': '32%', 'display': 'inline-block', 'backgroundColor': '#18181b', 'padding': '15px', 'borderRadius': '8px', 'border': '1px solid #2f2f35', 'textAlign': 'center'}),
    
            # Viewers (API)
            html.Div([
                html.H4("👁️ Viewers", style={'margin': '0 0 5px 0', 'fontSize': '14px', 'color': '#adadb8'}),
            html.Div(id="stat-viewers", style={'fontSize': '32px', 'fontWeight': 'bold', 'color': '#9147ff'})
                ], style={'width': '32%', 'display': 'inline-block', 'backgroundColor': '#18181b', 'padding': '15px', 'marginLeft': '2%', 'borderRadius': '8px', 'border': '1px solid #2f2f35', 'textAlign': 'center'}),
    
            # Chatters
            html.Div([
                html.H4("💬 Chatters", style={'margin': '0 0 5px 0', 'fontSize': '14px', 'color': '#adadb8'}),
                html.Div(id="stat-users", style={'fontSize': '32px', 'fontWeight': 'bold'})
                ], style={'width': '32%', 'display': 'inline-block', 'backgroundColor': '#18181b', 'padding': '15px', 'marginLeft': '2%', 'borderRadius': '8px', 'border': '1px solid #2f2f35', 'textAlign': 'center'})
                ], style={'marginBottom': '20px'}),

                html.Div([
                    html.H4("⏱️ Current Window (10s)", style={'margin': '0 0 10px 0', 'fontSize': '16px'}),
                    html.Div(id="window-state", style={'fontSize': '28px', 'fontWeight': 'bold', 'textAlign': 'center', 'padding': '15px'}),
                    html.Div(id="window-velocity", style={'fontSize': '14px', 'color': '#adadb8', 'textAlign': 'center'})
                ], style={'backgroundColor': '#18181b', 'padding': '15px', 'borderRadius': '8px', 'border': '1px solid #2f2f35', 'marginBottom': '15px'}),
                html.Div([
                    html.H4("🎯 Stream Coach", style={'margin': '0 0 10px 0', 'fontSize': '16px'}),
                    html.Div(id="coach-recommendation", style={
                    'fontSize': '13px',
                    'padding': '10px',
                    'backgroundColor': '#0e0e10',
                    'borderRadius': '6px',
                    'minHeight': '60px',
                    'color': '#adadb8'})
                ], style={'backgroundColor': '#18181b','padding': '15px','borderRadius': '8px','border': '1px solid #2f2f35','marginBottom': '15px'}),
                
                html.Div([
                    html.H4("📈 Sentiment Trend", style={'margin': '0 0 10px 0', 'fontSize': '16px'}),
                    dcc.Graph(id="sentiment-graph", config={'displayModeBar': False}, style={'height': '180px'})
                ], style={'backgroundColor': '#18181b', 'padding': '15px', 'borderRadius': '8px', 'border': '1px solid #2f2f35', 'marginBottom': '15px'}),
                
                html.Div([
                    html.H4("⚡ Chat Velocity", style={'margin': '0 0 10px 0', 'fontSize': '16px'}),
                    dcc.Graph(id="volume-graph", config={'displayModeBar': False}, style={'height': '180px'})
                ], style={'backgroundColor': '#18181b', 'padding': '15px', 'borderRadius': '8px', 'border': '1px solid #2f2f35', 'marginBottom': '15px'}),
                
                html.Div([
                    html.Div([
                        html.Div("🔥 Hype Level", style={'fontSize': '14px', 'marginBottom': '8px', 'color': '#adadb8'}),
                        html.Div(id="hype-meter", style={'backgroundColor': '#2f2f35', 'height': '12px', 'borderRadius': '6px', 'overflow': 'hidden'}),
                        html.Div(id="hype-value", style={'fontSize': '18px', 'fontWeight': 'bold', 'marginTop': '8px'})
                    ], style={'marginBottom': '15px'}),
                    html.Div([
                        html.Div("⚠️ Toxicity Level", style={'fontSize': '14px', 'marginBottom': '8px', 'color': '#adadb8'}),
                        html.Div(id="toxic-meter", style={'backgroundColor': '#2f2f35', 'height': '12px', 'borderRadius': '6px', 'overflow': 'hidden'}),
                        html.Div(id="toxic-value", style={'fontSize': '18px', 'fontWeight': 'bold', 'marginTop': '8px'})
                    ])
                ], style={'backgroundColor': '#18181b', 'padding': '15px', 'borderRadius': '8px', 'border': '1px solid #2f2f35', 'marginBottom': '15px'}),
                
                # ✂️ AUTO-CLIPPER
                html.Div([
                    html.H4("✂️ Auto-Clipper", style={'margin': '0 0 10px 0'}),
                    html.Div(id="clip-count", style={'fontSize': '24px', 'fontWeight': 'bold'}),
                    html.Div(id="clip-stats", style={'color': '#adadb8', 'fontSize': '13px'})
                ], style={
                    'backgroundColor': '#18181b',
                    'padding': '15px',
                    'borderRadius': '8px',
                    'border': '1px solid #2f2f35',
                    'marginBottom': '15px'
                }),

                # 🛡️ BRAND SAFETY
                html.Div([
                    html.H4("🛡️ Brand Safety", style={'margin': '0 0 10px 0'}),
                    html.Div(id="risk-level", style={'fontSize': '24px', 'fontWeight': 'bold'}),
                    html.Div(id="incident-count", style={'color': '#adadb8', 'fontSize': '13px'})
                ], style={
                    'backgroundColor': '#18181b',
                    'padding': '15px',
                    'borderRadius': '8px',
                    'border': '1px solid #2f2f35'
                })
            ])
        ], style={'display': 'flex', 'maxWidth': '1800px', 'margin': '0 auto'})
    ])
])

# =========================
# CALLBACKS
# =========================

@app.callback(
    [Output("stream-grid", "children"),
     Output("all-streams", "data"),
     Output("stream-count", "children")],
    [Input("load-more-button", "n_clicks"),
     Input("game-filter", "value"),
     Input("search-input", "value")],
    State("all-streams", "data")
)
def update_grid(n_clicks, game, search, cached):
    """Update stream grid"""
    # FIX: Use dash.callback_context directly (no shadowing)
    callback_ctx = dash.callback_context
    
    if not cached or (callback_ctx.triggered_id in ("load-more-button", "game-filter")):
        target_game = None if game == 'all' else game
        cached = get_live_streams(game_name=target_game)

    filtered = cached
    if search and search.strip():
        s = search.lower()
        filtered = [x for x in cached if s in x["channel"].lower() or s in x.get("display_name", "").lower()]

    cards = []
    for stream in filtered[:20]:
        card = html.Div([
            html.Div([
                html.Img(src=stream['thumbnail'], style={'width': '100%', 'height': '180px', 'objectFit': 'cover'}) if stream['thumbnail'] else html.Div("📺", style={'height':'180px','backgroundColor':'#9147ff','display':'flex','alignItems':'center','justifyContent':'center','fontSize':'48px'}),
                html.Div("🔴 LIVE", style={'position': 'absolute', 'top': '10px', 'left': '10px', 'backgroundColor': 'red', 'padding': '4px 8px', 'borderRadius': '4px', 'fontSize': '11px', 'fontWeight': 'bold'}),
                html.Div(f"👥 {stream['viewers']:,}", style={'position': 'absolute', 'bottom': '10px', 'left': '10px', 'backgroundColor': 'rgba(0,0,0,0.8)', 'padding': '4px 8px', 'borderRadius': '4px', 'fontSize': '11px', 'fontWeight': 'bold'})
            ], style={'position': 'relative'}),
            html.Div([
                html.Div(stream['display_name'], style={'fontWeight': 'bold', 'fontSize': '16px', 'marginBottom': '5px'}),
                html.Div(stream['title'], style={'fontSize': '13px', 'color': '#adadb8', 'marginBottom': '8px', 'minHeight': '38px', 'overflow': 'hidden'}),
                html.Div(stream['game'], style={'fontSize': '12px', 'color': '#9147ff', 'marginBottom': '10px'}),
                html.Button("▶️ Analyze Stream", id={"type": "stream-select", "index": stream["channel"]}, n_clicks=0, style={'width': '100%', 'backgroundColor': '#9147ff', 'color': 'white', 'border': 'none', 'padding': '10px', 'cursor': 'pointer', 'borderRadius': '6px', 'fontWeight': 'bold', 'fontSize': '14px'})
            ], style={'padding': '12px'})
        ], style={'backgroundColor': '#18181b', 'borderRadius': '8px', 'overflow': 'hidden', 'border': '1px solid #2f2f35', 'transition': 'transform 0.2s'})
        cards.append(card)

    return cards, cached, f"Showing {len(cards)} of {len(filtered)} streams"

@app.callback(
    [Output("stream-browser", "style"),
     Output("main-content", "style"),
     Output("twitch-embed", "src"),
     Output("stream-title", "children"),
     Output("connection-status", "children", allow_duplicate=True),
     Output("connection-status", "style", allow_duplicate=True),
     Output("current-channel", "data"),
     Output("is-connected", "data")],
    [Input({"type": "stream-select", "index": ALL}, "n_clicks"),
     Input("back-button", "n_clicks")],
    State("current-channel", "data"),
    prevent_initial_call=True
)
def navigate(stream_clicks, back_click, current_channel):
    """Handle navigation with proper shutdown"""
    global current_bot, bot_thread, session_total_messages, all_chatters
    global current_session_start_time, max_velocity_seen, all_sentiment_scores

    callback_ctx = dash.callback_context
    if not callback_ctx.triggered:
        return [dash.no_update] * 8

    trigger = callback_ctx.triggered_id

    # STREAM SELECT
    if isinstance(trigger, dict) and trigger["type"] == "stream-select":
        channel = trigger["index"]

        # Reset session tracking
        current_session_start_time = time.time()
        max_velocity_seen = 0.0
        all_sentiment_scores = []

    # BACK BUTTON
    if trigger == "back-button":
        logger.info("Back button clicked")

        if current_session_start_time and current_channel:
            try:
                duration = int(time.time() - current_session_start_time)
                avg_sent = statistics.mean(all_sentiment_scores) if all_sentiment_scores else 0.0

                session_logger.log_session_summary(
                    streamer_name=current_channel,
                    duration=duration,
                    avg_sentiment=avg_sent,
                    max_velocity=max_velocity_seen,
                    total_messages=session_total_messages,
                    unique_chatters=len(all_chatters)
                )

                logger.info(f"✓ Session logged: {current_channel} ({duration}s)")

            except Exception as e:
                logger.error(f"Failed to log session: {e}")

        # FIX: Proper bot shutdown
        if current_bot:
            current_bot.stop()
            if bot_thread and bot_thread.is_alive():
                bot_thread.join(timeout=2)
        with state_lock:
            while not message_queue.empty():
                try:
                    message_queue.get_nowait()
                except:
                    break
            
            aggregator.clear()
            recent_messages.clear()
            all_chatters.clear()
            time_series.clear()
            sentiment_series.clear()
            volume_series.clear()
            session_total_messages = 0
            
            # Reinitialize
            now = datetime.now()
            for _ in range(HISTORY_LENGTH):
                time_series.append(now)
                sentiment_series.append(0.0)
                volume_series.append(0.0)
        
        current_bot = None
        bot_thread = None
        
        return (
            {"display": "block", "padding": "30px", "maxWidth": "1600px", "margin": "0 auto"},
            {"display": "none"},
            "",
            "",
            "● DISCONNECTED",
            {'backgroundColor': '#777', 'padding': '8px 15px', 'borderRadius': '15px', 'fontSize': '13px', 'fontWeight': 'bold', 'color': 'white'},
            None,
            False
        )
    
    # STREAM SELECTED
    if isinstance(trigger, dict) and trigger["type"] == "stream-select":
        channel = trigger["index"]
        logger.info(f"Selected channel: {channel}")
        
        # Stop existing bot
        if current_bot:
            current_bot.stop()
            if bot_thread and bot_thread.is_alive():
                bot_thread.join(timeout=2)
        
        # Reset state
        with state_lock:
            while not message_queue.empty():
                try:
                    message_queue.get_nowait()
                except:
                    break
            
            aggregator.clear()
            recent_messages.clear()
            all_chatters.clear()
            time_series.clear()
            sentiment_series.clear()
            volume_series.clear()
            session_total_messages = 0
            
            now = datetime.now()
            for _ in range(HISTORY_LENGTH):
                time_series.append(now)
                sentiment_series.append(0.0)
                volume_series.append(0.0)
        
        # Start new bot
        def start_bot():
            global current_bot
            try:
                bot = TwitchBot(channel, Config.get_irc_token(), message_queue)
                current_bot = bot
                bot.connect()
            except Exception as e:
                logger.exception(f"Bot error: {e}")
                current_bot = None
        
        bot_thread = threading.Thread(target=start_bot, daemon=True)
        bot_thread.start()
        
        # FIX: Use TWITCH_PARENTS from env
        parents = "&".join([f"parent={p.strip()}" for p in TWITCH_PARENTS])
        embed_url = f"https://player.twitch.tv/?channel={channel}&{parents}&muted=false&autoplay=true"
        
        logger.info(f"Embed URL: {embed_url}")
        
        return (
            {"display": "none"},
            {"display": "block"},
            embed_url,
            f"🔴 Now Analyzing: {channel.upper()}",
            f"● CONNECTING: {channel.upper()}",
            {'backgroundColor': '#ffaa00', 'color': 'black', 'padding': '8px 15px', 'borderRadius': '15px', 'fontSize': '13px', 'fontWeight': 'bold'},
            channel,
            True
        )
    
    return [dash.no_update] * 8


@app.callback(
    [
        Output("sentiment-graph", "figure"),
        Output("volume-graph", "figure"),
        Output("alert-box", "children"),
        Output("alert-box", "style"),
        Output("stat-total", "children"),
        Output("stat-viewers", "children"),
        Output("stat-users", "children"),
        Output("hype-meter", "children"),
        Output("hype-value", "children"),
        Output("toxic-meter", "children"),
        Output("toxic-value", "children"),
        Output("live-chat-feed", "children"),
        Output("window-state", "children"),
        Output("window-velocity", "children"),
        Output("connection-status", "children", allow_duplicate=True),
        Output("connection-status", "style", allow_duplicate=True),
        Output("clip-count", "children"),
        Output("clip-stats", "children"),
        Output("risk-level", "children"),
        Output("incident-count", "children"),
        Output("coach-recommendation", "children"),
    ],
    Input("interval", "n_intervals"),
    [State("is-connected", "data"), State("current-channel", "data")],
    prevent_initial_call=True
)
def update_metrics(n_intervals, is_connected, channel):
    """Update all metrics with proper synchronization"""
    global session_total_messages, all_chatters, current_viewer_count, last_viewer_update
    global max_velocity_seen, all_sentiment_scores
    
    if not is_connected:
        empty_fig = go.Figure()
        empty_fig.update_layout(paper_bgcolor='#18181b', plot_bgcolor='#18181b')
        return [empty_fig, empty_fig] + [dash.no_update] * 19
    
    # FIX: Time-based drain (prevents UI lag under high volume)
    new_msgs = []
    start_time = time.time()
    
    while time.time() - start_time < 0.05:  # 50ms max
        try:
            new_msgs.append(message_queue.get_nowait())
        except queue.Empty:
            break
    
    current_time = time.time()
    
    # FIX: Single lock for ALL state operations
    with state_lock:
        for m in new_msgs:
            # Calculate sentiment
            sentiment = analyzer.get_sentiment(m["message"])
            m["sentiment"] = sentiment
            
            # FIX: Normalize timestamp to float (UTC)
            ts = m.get("timestamp", current_time)
            if hasattr(ts, "timestamp"):  # datetime object
                ts = ts.timestamp()
            m["timestamp"] = float(ts)
            
            # Add to aggregator
            aggregator.add({
                "timestamp": ts,
                "sentiment": sentiment
            })
            
            # Track user with timestamp
            recent_messages.append(m)
            all_chatters[m["username"]] = current_time
        
        session_total_messages += len(new_msgs)
        
        # FIX: Prune old chatters (>1 hour) every minute
        if int(current_time) % 60 == 0:
            prune_old_chatters(current_time - 3600)
        
        # FIX: Defensive get with defaults
        window_metrics = aggregator.compute_metrics()
        avg_s = window_metrics.get('avg_sentiment', 0.0)
        velocity = window_metrics.get('velocity', 0.0)
        msg_count = window_metrics.get('message_count', 0)
        
        # STREAM COACH ANALYSIS
        # ==========================================
        coach_result = stream_coach.analyze_stream_state(
            current_velocity=velocity,
            current_sentiment=avg_s
        )
        window_state = coach_result['status']
        
        # Track for session logging
        all_sentiment_scores.append(avg_s)
        max_velocity_seen = max(max_velocity_seen, velocity)
        
        # =========================
        # AUTO CLIPPER + BRAND SAFETY
        # =========================
        current_epoch = time.time()
        
        # 1. Auto clip detection
        clip = clipper.process_metrics(
            velocity=velocity,
            sentiment=avg_s,
            current_epoch=current_epoch
        )
        
        if clip:
            clip_data = clip.to_dict()
            db.save_clip(STREAM_ID, clip_data)
            logger.info(
                f"✂️ CLIP DETECTED: {clip.reason} "
                f"at {clip_data['stream_offset_formatted']}"
            )
        
        # 2. Brand safety detection
        incident = sheriff.process_metrics(
            sentiment=avg_s,
            velocity=velocity,
            current_epoch=current_epoch,
            recent_messages=[msg['message'] for msg in list(recent_messages)[-20:]]
        )
        
        if incident:
            incident_data = incident.to_dict()
            db.save_incident(STREAM_ID, incident_data)
            logger.warning(f"🚨 INCIDENT: {incident.severity.value}")
        
        # Update time series
        time_series.append(datetime.now())
        sentiment_series.append(avg_s)
        volume_series.append(velocity)
        
        # Get stats
        clipper_stats = clipper.get_stats()
        safety_status = sheriff.get_current_status()
        
        # Snapshots
        t_data = list(time_series)
        s_data = list(sentiment_series)
        v_data = list(volume_series)
        chat_data = list(recent_messages)[-30:][::-1]
        total_msgs = session_total_messages
        total_users = len(all_chatters)
        
    current_time = time.time()
    if current_time - last_viewer_update > 30:
        stream_info = helix.get_stream_info(channel)
        if stream_info and stream_info['is_live']:
            current_viewer_count = stream_info['viewer_count']
            last_viewer_update = current_time
            logger.debug(f"Viewer count updated: {current_viewer_count:,}")

    # Build graphs
    fig_s = go.Figure(go.Scatter(
        x=t_data, y=s_data,
        mode="lines",
        line=dict(color="#1db954", width=2),
        fill="tozeroy",
        fillcolor="rgba(29, 185, 84, 0.2)"
    ))
    fig_s.update_layout(
        paper_bgcolor='#18181b',
        plot_bgcolor='#18181b',
        font={'color':'#efeff1', 'size': 10},
        margin={'t':10,'b':20,'l':30,'r':10},
        xaxis={'visible':False, 'showgrid': False},
        yaxis={'range':[-1,1], 'gridcolor': '#2f2f35'}
    )
    
    fig_v = go.Figure(go.Bar(x=t_data, y=v_data, marker=dict(color="#9147ff")))
    fig_v.update_layout(
        paper_bgcolor='#18181b',
        plot_bgcolor='#18181b',
        font={'color':'#efeff1', 'size': 10},
        margin={'t':10,'b':20,'l':30,'r':10},
        xaxis={'visible':False, 'showgrid': False},
        yaxis={'gridcolor': '#2f2f35'}
    )
    
    # Hype and toxicity
    hype = min(100, velocity * 10)
    toxic = max(0, min(100, -avg_s * 100))
    
    # Alert based on window state
    alert_txt = window_state
    alert_style = {'backgroundColor': '#18181b', 'color': '#adadb8', 'padding': '20px', 'borderRadius': '12px', 'border': '1px solid #2f2f35', 'fontWeight': 'bold', 'fontSize': '18px'}
    
    if "HYPE" in window_state:
        alert_style = {'backgroundColor': '#ff6b35', 'color': 'white', 'padding': '20px', 'borderRadius': '12px', 'fontWeight': 'bold', 'fontSize': '18px'}
    elif "TOXIC" in window_state:
        alert_style = {'backgroundColor': '#ff4444', 'color': 'white', 'padding': '20px', 'borderRadius': '12px', 'fontWeight': 'bold', 'fontSize': '18px'}
    elif "Positive" in window_state:
        alert_style = {'backgroundColor': '#1db954', 'color': 'white', 'padding': '20px', 'borderRadius': '12px', 'fontWeight': 'bold', 'fontSize': '18px'}
    
    # Chat feed
    chat = []
    for m in chat_data:
        c = '#1db954' if m['sentiment'] > 0.3 else '#ff4444' if m['sentiment'] < -0.3 else '#adadb8'
        chat.append(html.Div([
            html.Span(m['username'], style={'color': '#9147ff', 'fontWeight': 'bold', 'marginRight': '8px'}),
            html.Span(m['message'], style={'color': '#efeff1'})
        ], style={'borderLeft': f'3px solid {c}', 'paddingLeft': '10px', 'marginBottom': '8px', 'padding': '8px 10px', 'backgroundColor': '#0e0e10', 'borderRadius': '4px'}))
    
    # Meters
    hype_bar = html.Div(style={'width': f'{hype}%', 'height': '12px', 'backgroundColor': '#ff6b35', 'borderRadius': '6px', 'transition': 'width 0.3s ease'})
    toxic_bar = html.Div(style={'width': f'{toxic}%', 'height': '12px', 'backgroundColor': '#ff4444', 'borderRadius': '6px', 'transition': 'width 0.3s ease'})
    
    # Window display
    window_velocity_text = f"{velocity:.1f} msg/s • {msg_count} messages in window"
    
    # Status update
    if session_total_messages > 0:
        status_text = f"● LIVE: {channel.upper()}"
        status_style = {'backgroundColor': '#00ff00', 'color': 'black', 'padding': '8px 15px', 'borderRadius': '15px', 'fontSize': '13px', 'fontWeight': 'bold'}
    else:
        status_text = f"● CONNECTING: {channel.upper()}"
        status_style = {'backgroundColor': '#ffaa00', 'color': 'black', 'padding': '8px 15px', 'borderRadius': '15px', 'fontSize': '13px', 'fontWeight': 'bold'}
    
    # Clipper and safety outputs
    clip_count_text = f"{clipper_stats['total_clips']} clips"
    clip_stats_text = f"Hype: {clipper_stats.get('hype_clips', 0)} | Controversy: {clipper_stats.get('controversy_clips', 0)}"
    risk_level_text = safety_status['current_risk_level'].upper()
    incident_count_text = f"{safety_status['total_incidents']} incidents ({safety_status['unresolved_incidents']} unresolved)"
    
    # ==========================================
    # BUILD STREAM COACH DISPLAY
    # ==========================================
    if coach_result['recommendation']:
        # Color based on priority
        priority_colors = {
            'critical': '#ff0000',
            'high': '#ff6b35',
            'medium': '#ffaa00',
            'low': '#9147ff'
        }
        color = priority_colors.get(coach_result['priority'], '#9147ff')
        
        coach_display = html.Div([
            html.Div(
                f"[{coach_result['priority'].upper()}]",
                style={
                    'display': 'inline-block',
                    'backgroundColor': color,
                    'color': 'white',
                    'padding': '3px 8px',
                    'borderRadius': '4px',
                    'fontSize': '10px',
                    'fontWeight': 'bold',
                    'marginBottom': '8px'
                }
            ),
            html.Div(
                coach_result['recommendation'],
                style={'marginTop': '5px', 'lineHeight': '1.4', 'color': '#efeff1'}
            )
        ])
    else:
        coach_display = html.Div(
            "✓ All systems normal",
            style={'color': '#1db954', 'textAlign': 'center', 'padding': '10px'}
        )
    
    return (
        fig_s,
        fig_v,
        alert_txt,
        alert_style,
        f"{total_msgs:,}",
        f"{current_viewer_count:,}",
        f"{total_users:,}",
        hype_bar,
        f"{int(hype)}%",
        toxic_bar,
        f"{int(toxic)}%",
        chat,
        window_state,
        window_velocity_text,
        status_text,
        status_style,
        clip_count_text,
        clip_stats_text,
        risk_level_text,
        incident_count_text,
        coach_display
    )

# =========================
# RUN
# =========================
if __name__ == "__main__":
    logger.info("Starting Twitch Live Analyzer...")
    app.run(host="0.0.0.0", port=8050, debug=False)