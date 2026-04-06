"""
twitch_listener.py - Robust IRC Bot with Exponential Backoff
Handles Twitch IRC connections with automatic reconnection,
metrics tracking, and protocol-compliant parsing.
"""
import socket
import select
import time
import re
import logging
import random
import queue
import codecs
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

class TwitchBot:
    def __init__(self, channel, token, msg_queue):
        self.server = 'irc.chat.twitch.tv'
        self.port = 6667
        self.channel = f"#{channel.lstrip('#').lower()}"
        self.token = token if token.startswith('oauth:') else f'oauth:{token}'
        self.queue = msg_queue
        self.sock = None
        self.running = False
        self.connected = False
        
        # Use anonymous username format
        self.nick = f"justinfan{random.randint(10000, 99999)}"
        
        self.metrics = {
            "received": 0,
            "processed": 0,
            "dropped": 0,
            "reconnects": 0
        }
        
        # Pre-compile regex for performance
        self.msg_regex = re.compile(r":(\w+)!\w+@\w+\.tmi\.twitch\.tv PRIVMSG #\w+ :(.*)")
        
        logger.info(f"[TwitchBot] Created for channel: {self.channel}")
    
    def connect(self):
        """Main loop with exponential backoff and clean shutdown support."""
        self.running = True
        attempt = 0
        
        while self.running:
            connection_start = time.time()
            
            try:
                self._connect_and_listen()
            except Exception as e:
                logger.error(f"[{self.channel}] Connection lost: {e}")
            finally:
                self._close_socket()
                self.connected = False
            
            if not self.running:
                break
            
            self.metrics["reconnects"] += 1
            
            # Backoff logic
            duration = time.time() - connection_start
            if duration > 30:
                attempt = 0
                logger.info(f"[{self.channel}] Resetting backoff (stable for {duration:.1f}s)")
            
            wait_time = min(2 ** attempt, 60)
            logger.warning(f"🔄 Reconnecting to {self.channel} in {wait_time}s... (attempt {attempt + 1})")
            
            # Interruptible sleep
            for _ in range(int(wait_time * 10)):
                if not self.running:
                    return
                time.sleep(0.1)
            
            attempt += 1
    
    def _connect_and_listen(self):
        """Establish socket connection and authenticate."""
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.settimeout(None)  # select() handles timeout
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        
        logger.info(f"[{self.channel}] Connecting to {self.server}:{self.port}...")
        print(f"🔌 Connecting to {self.channel}...")
        
        self.sock.connect((self.server, self.port))
        
        # Auth & Join
        self.send_cmd(f"PASS {self.token}")
        self.send_cmd(f"NICK {self.nick}")
        self.send_cmd("CAP REQ :twitch.tv/tags twitch.tv/commands")
        self.send_cmd(f"JOIN {self.channel}")
        
        # Wait for join confirmation
        time.sleep(0.5)
        
        logger.info(f"[{self.channel}] Starting listen loop...")
        self.listen()
    
    def listen(self):
        """Main message processing loop."""
        decoder = codecs.getincrementaldecoder("utf-8")(errors='ignore')
        buffer = ""
        
        while self.running:
            try:
                if not self.sock:
                    break
                
                # Non-blocking select with 1 second timeout
                ready, _, _ = select.select([self.sock], [], [], 1.0)
                
                if not self.running:
                    break
                
                if not ready:
                    continue
                
                data = self.sock.recv(4096)
                if not data:
                    raise ConnectionError("Socket closed by server")
                
                # Decode incrementally to handle multi-byte characters
                buffer += decoder.decode(data, final=False)
                
                if '\r\n' in buffer:
                    lines = buffer.split('\r\n')
                    buffer = lines.pop()  # Keep incomplete fragment
                    
                    for line in lines:
                        if line:
                            self.metrics["received"] += 1
                            self.process_line(line)
            
            except (socket.error, OSError) as e:
                raise ConnectionError(f"Socket error: {e}")
        
        logger.info(f"[{self.channel}] Listen loop ended")
        print(f"👋 Disconnected from {self.channel}")
    
    def process_line(self, line):
        """Process individual IRC message."""
        # Handle PING (echo payload back)
        if line.startswith("PING"):
            payload = line.split(' ', 1)[1] if ' ' in line else ':tmi.twitch.tv'
            self.send_cmd(f"PONG {payload}")
            return
        
        # Detect JOIN confirmation
        if "JOIN" in line and self.channel in line and self.nick in line:
            self.connected = True
            logger.info(f"✅ JOIN confirmed for {self.channel}")
            print(f"✅ JOINED {self.channel}")
            return
        
        # Parse PRIVMSG (chat messages)
        match = self.msg_regex.search(line)
        
        if match:
            username, message = match.groups()
            
            try:
                # UTC-aware timestamp
                ts = datetime.now(timezone.utc).timestamp()
                
                # Non-blocking put
                self.queue.put_nowait({
                    'username': username,
                    'message': message.strip(),
                    'timestamp': ts
                })
                self.metrics["processed"] += 1
                
                # Log stats periodically
                if self.metrics["processed"] % 500 == 0:
                    self._log_stats()
            
            except queue.Full:
                self.metrics["dropped"] += 1
    
    def send_cmd(self, cmd):
        """Send IRC command."""
        if self.sock:
            try:
                self.sock.sendall(f"{cmd}\r\n".encode("utf-8"))
            except (socket.error, OSError):
                pass
    
    def _close_socket(self):
        """Safely close socket."""
        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
                self.sock.close()
            except:
                pass
            self.sock = None
    
    def _log_stats(self):
        """Log connection statistics."""
        m = self.metrics
        logger.info(
            f"[{self.channel}] STATS: "
            f"RX={m['received']} | "
            f"PROC={m['processed']} | "
            f"DROP={m['dropped']} | "
            f"RECONN={m['reconnects']}"
        )
    
    def stop(self):
        """Stop the bot."""
        logger.info(f"[{self.channel}] Stopping bot...")
        print(f"🛑 Stopping {self.channel}...")
        self.running = False
        self._close_socket()
        logger.info(f"[{self.channel}] Bot stopped")
        print(f"✅ Stopped {self.channel}")