"""
Brand Safety Sheriff: Real-time toxicity monitoring.
"""

import time
import logging
from enum import Enum
from collections import deque
from .timestamp_manager import SafetyIncident

logger = logging.getLogger(__name__)


class RiskLevel(Enum):
    SAFE = "safe"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class BrandSafetySheriff:
    """
    Real-time brand safety monitoring.
    
    Detection Rules:
    - CRITICAL: sentiment <-0.7 + velocity >5
    - HIGH: sentiment <-0.6 sustained
    - MEDIUM: sentiment <-0.4 + velocity >3
    - LOW: sentiment <-0.3 sustained
    """
    
    def __init__(self, stream_start_epoch,
                 critical_sentiment=-0.7,
                 high_sentiment=-0.6,
                 medium_sentiment=-0.4,
                 low_sentiment=-0.3,
                 alert_callback=None):
        self.stream_start_epoch = stream_start_epoch
        self.thresholds = {
            RiskLevel.CRITICAL: critical_sentiment,
            RiskLevel.HIGH: high_sentiment,
            RiskLevel.MEDIUM: medium_sentiment,
            RiskLevel.LOW: low_sentiment
        }
        self.alert_callback = alert_callback
        
        self.incidents = []
        self.current_risk_level = RiskLevel.SAFE
        self.sentiment_history = deque(maxlen=30)
        self.last_alert_time = 0
        self.alert_cooldown = 30
        
        logger.info("BrandSafetySheriff initialized")
    
    def process_metrics(self, sentiment, velocity, current_epoch, recent_messages=None):
        """
        Process metrics and detect incidents.
        Returns SafetyIncident if detected, None otherwise.
        """
        self.sentiment_history.append(sentiment)
        
        # Calculate risk level
        risk_level = self._calculate_risk_level(sentiment, velocity)
        
        # Check for state change
        if risk_level != self.current_risk_level:
            if risk_level != RiskLevel.SAFE:
                # Risk escalation
                incident = SafetyIncident(
                    stream_start_epoch=self.stream_start_epoch,
                    incident_epoch=current_epoch,
                    severity=risk_level,
                    trigger_type=self._get_trigger_type(risk_level, sentiment, velocity),
                    sentiment=sentiment,
                    velocity=velocity,
                    toxic_keywords=[]
                )
                
                self.incidents.append(incident)
                
                # Trigger alert if cooldown passed
                if current_epoch - self.last_alert_time > self.alert_cooldown:
                    if self.alert_callback:
                        self.alert_callback(incident)
                    self.last_alert_time = current_epoch
                
                self.current_risk_level = risk_level
                logger.warning(f"🚨 INCIDENT: {risk_level.value}")
                return incident
            else:
                # Risk resolved
                self.current_risk_level = RiskLevel.SAFE
        
        return None
    
    def _calculate_risk_level(self, sentiment, velocity):
        """Calculate current risk level"""
        # CRITICAL
        if sentiment <= self.thresholds[RiskLevel.CRITICAL] and velocity > 5.0:
            return RiskLevel.CRITICAL
        
        # HIGH (sustained negative)
        elif sentiment <= self.thresholds[RiskLevel.HIGH]:
            if len(self.sentiment_history) >= 10:
                recent_negative = sum(1 for s in list(self.sentiment_history)[-10:] if s < -0.5)
                if recent_negative >= 5:
                    return RiskLevel.HIGH
        
        # MEDIUM
        elif sentiment <= self.thresholds[RiskLevel.MEDIUM] and velocity > 3.0:
            return RiskLevel.MEDIUM
        
        # LOW
        elif sentiment <= self.thresholds[RiskLevel.LOW]:
            if len(self.sentiment_history) >= 15:
                recent_negative = sum(1 for s in list(self.sentiment_history)[-15:] if s < -0.3)
                if recent_negative >= 10:
                    return RiskLevel.LOW
        
        return RiskLevel.SAFE
    
    def _get_trigger_type(self, risk_level, sentiment, velocity):
        """Determine trigger type"""
        if risk_level == RiskLevel.CRITICAL:
            return "critical_toxicity_spike"
        elif velocity > 5.0:
            return "high_velocity_negative"
        else:
            return "sustained_negative_sentiment"
    
    def get_current_status(self):
        """Get current status"""
        unresolved = sum(1 for i in self.incidents if not i.resolved)
        return {
            'current_risk_level': self.current_risk_level.value,
            'total_incidents': len(self.incidents),
            'unresolved_incidents': unresolved
        }
    
    def get_all_incidents(self):
        """Get all incidents as dicts"""
        return [incident.to_dict() for incident in self.incidents]