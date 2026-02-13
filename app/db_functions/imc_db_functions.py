"""
Database helper functions for IMC incident management
All functions use SQLAlchemy ORM for consistency with pipeline architecture
"""
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_
from app.db_functions.db_schema2 import (
    Incidents, ProcessedEmails, OrphanedResolutions, RawEmail  # Use RawEmail instead
)
from typing import Optional, Dict, List


# ============================================
# IDEMPOTENCY CHECKS
# ============================================

def email_exists_in_processed_emails(db: Session, email_id: str) -> bool:
    """Check if email has already been processed"""
    return db.query(ProcessedEmails).filter(
        ProcessedEmails.email_id == email_id
    ).first() is not None


# ============================================
# EMAIL METADATA - USE EXISTING RawEmail TABLE
# ============================================

def get_email_metadata(db: Session, email_id: str) -> Optional[Dict]:
    """Retrieve email metadata from RawEmail table"""
    email = db.query(RawEmail).filter(
        RawEmail.email_id == email_id
    ).first()
    
    if not email:
        return None
    
    return {
        'email_id': email.email_id,
        'subject': email.subject,
        'body': email.body,
        'from_email': email.sender,
        'received_at': email.received_at
    }


# ============================================
# INCIDENT QUERIES
# ============================================

def get_latest_incident_for_device(db: Session, device_id: str) -> Optional[Dict]:
    """Get the most recent incident (open or resolved) for a device"""
    incident = db.query(Incidents).filter(
        Incidents.device_id == device_id
    ).order_by(Incidents.created_at.desc()).first()
    
    if not incident:
        return None
    
    return {
        'id': incident.id,
        'device_id': incident.device_id,
        'status': incident.status,
        'created_at': incident.created_at,
        'resolved_at': incident.resolved_at,
        'last_email_timestamp': incident.last_email_timestamp,
        'pending_resolution': incident.pending_resolution,
        'resolution_email_timestamp': incident.resolution_email_timestamp,
        'flapper_count': incident.flapper_count,
        'flapper_window_start': incident.flapper_window_start,
        'jira_ticket_sent': incident.jira_ticket_sent,
        'last_state_change_at': incident.last_state_change_at
    }


def get_open_incident_for_device(db: Session, device_id: str) -> Optional[Dict]:
    """Get currently open incident for a device"""
    incident = db.query(Incidents).filter(
        and_(
            Incidents.device_id == device_id,
            Incidents.status == 'open'
        )
    ).first()
    
    if not incident:
        return None
    
    return {
        'id': incident.id,
        'device_id': incident.device_id,
        'status': incident.status,
        'created_at': incident.created_at,
        'resolved_at': incident.resolved_at,
        'last_email_timestamp': incident.last_email_timestamp,
        'pending_resolution': incident.pending_resolution,
        'resolution_email_timestamp': incident.resolution_email_timestamp,
        'flapper_count': incident.flapper_count,
        'flapper_window_start': incident.flapper_window_start,
        'jira_ticket_sent': incident.jira_ticket_sent,
        'last_state_change_at': incident.last_state_change_at
    }


# ============================================
# INCIDENT CREATION
# ============================================

def create_new_incident(db: Session, device_id: str, created_at: datetime,
                       last_email_timestamp: datetime, status: str = 'open',
                       flapper_count: int = 0, jira_ticket_sent: bool = False) -> int:
    """Create a new incident and return its ID"""
    incident = Incidents(
        device_id=device_id,
        status=status,
        created_at=created_at,
        last_email_timestamp=last_email_timestamp,
        flapper_count=flapper_count,
        jira_ticket_sent=jira_ticket_sent,
        last_state_change_at=created_at
    )
    db.add(incident)
    db.commit()
    db.refresh(incident)
    return incident.id


# ============================================
# INCIDENT UPDATES
# ============================================

def update_incident_timestamp(db: Session, incident_id: int, email_timestamp: datetime):
    """Update last_email_timestamp for duplicate DOWN emails"""
    db.query(Incidents).filter(Incidents.id == incident_id).update({
        'last_email_timestamp': email_timestamp
    })
    db.commit()


def update_incident_for_flapper(db: Session, incident_id: int, status: str,
                               last_email_timestamp: datetime, flapper_count: int,
                               flapper_window_start: datetime, last_state_change_at: datetime):
    """Reopen incident with flapper details"""
    db.query(Incidents).filter(Incidents.id == incident_id).update({
        'status': status,
        'last_email_timestamp': last_email_timestamp,
        'flapper_count': flapper_count,
        'flapper_window_start': flapper_window_start,
        'last_state_change_at': last_state_change_at,
        'resolved_at': None,
        'pending_resolution': False,
        'resolution_email_timestamp': None
    })
    db.commit()


def update_incident_pending_resolution(db: Session, incident_id: int,
                                      pending_resolution: bool,
                                      resolution_email_timestamp: datetime):
    """Set pending resolution flag when UP email arrives"""
    db.query(Incidents).filter(Incidents.id == incident_id).update({
        'pending_resolution': pending_resolution,
        'resolution_email_timestamp': resolution_email_timestamp
    })
    db.commit()


def resolve_incident(db: Session, incident_id: int, resolved_at: datetime,
                    pending_resolution: bool, last_state_change_at: datetime):
    """Mark incident as resolved"""
    db.query(Incidents).filter(Incidents.id == incident_id).update({
        'status': 'resolved',
        'resolved_at': resolved_at,
        'pending_resolution': pending_resolution,
        'last_state_change_at': last_state_change_at
    })
    db.commit()


def update_incident_jira_ticket_sent(db: Session, incident_id: int, sent: bool):
    """Mark that Jira ticket has been created for this incident"""
    db.query(Incidents).filter(Incidents.id == incident_id).update({
        'jira_ticket_sent': sent
    })
    db.commit()


# ============================================
# PROCESSED EMAILS TRACKING
# ============================================

def insert_processed_email(db: Session, email_id: str, device_id: str,
                          email_type: str, email_timestamp: datetime,
                          incident_id: Optional[int] = None):
    """Record that an email has been processed"""
    processed = ProcessedEmails(
        email_id=email_id,
        device_id=device_id,
        email_type=email_type,
        email_timestamp=email_timestamp,
        incident_id=incident_id
    )
    db.add(processed)
    db.commit()


def get_incident_state_history(db: Session, incident_id: int) -> List[Dict]:
    """Get state change history for an incident (for flapper context)"""
    emails = db.query(ProcessedEmails).filter(
        ProcessedEmails.incident_id == incident_id
    ).order_by(ProcessedEmails.email_timestamp).all()
    
    history = []
    for email in emails:
        history.append({
            'timestamp': email.email_timestamp.strftime('%H:%M'),
            'state': email.email_type
        })
    
    return history


# ============================================
# ORPHANED RESOLUTION HANDLING
# ============================================

def get_orphaned_resolution(db: Session, device_id: str, 
                           down_email_timestamp: datetime) -> Optional[Dict]:
    """Check if there's an orphaned UP email after this DOWN timestamp"""
    orphan = db.query(OrphanedResolutions).filter(
        and_(
            OrphanedResolutions.device_id == device_id,
            OrphanedResolutions.email_timestamp > down_email_timestamp
        )
    ).order_by(OrphanedResolutions.email_timestamp).first()
    
    if not orphan:
        return None
    
    return {
        'id': orphan.id,
        'device_id': orphan.device_id,
        'email_id': orphan.email_id,
        'email_timestamp': orphan.email_timestamp
    }


def store_orphaned_resolution(db: Session, device_id: str, email_id: str,
                             email_timestamp: datetime):
    """Store an orphaned UP email"""
    orphan = OrphanedResolutions(
        device_id=device_id,
        email_id=email_id,
        email_timestamp=email_timestamp
    )
    db.add(orphan)
    db.commit()


def handle_immediate_resolution(db: Session, incident_id: int, orphaned_up: Dict):
    """Immediately resolve incident using orphaned UP email"""
    resolve_incident(
        db=db,
        incident_id=incident_id,
        resolved_at=orphaned_up['email_timestamp'],
        pending_resolution=False,
        last_state_change_at=orphaned_up['email_timestamp']
    )


# ============================================
# AGED INCIDENT DETECTION
# ============================================

def get_aged_incidents(db: Session, aged_threshold_minutes: int = 5) -> List[Dict]:
    """
    Find incidents that have been open for more than threshold minutes
    and haven't had a Jira ticket sent yet
    
    Uses FOR UPDATE SKIP LOCKED to prevent race conditions in multi-process environment
    """
    threshold_time = datetime.now() - timedelta(minutes=aged_threshold_minutes)
    
    incidents = db.query(Incidents).filter(
        and_(
            Incidents.status == 'open',
            Incidents.jira_ticket_sent == False,
            Incidents.created_at <= threshold_time
        )
    ).with_for_update(skip_locked=True).all()
    
    result = []
    for incident in incidents:
        result.append({
            'id': incident.id,
            'device_id': incident.device_id,
            'created_at': incident.created_at,
            'last_email_timestamp': incident.last_email_timestamp
        })
    
    return result


def get_down_email_for_jira(db: Session, incident_id: int) -> Optional[Dict]:
    """
    Get the first DOWN email for an incident to create Jira ticket
    Joins ProcessedEmails with RawEmail to get full content
    """
    # Get the first DOWN email_id for this incident
    processed_email = db.query(ProcessedEmails).filter(
        and_(
            ProcessedEmails.incident_id == incident_id,
            ProcessedEmails.email_type == 'down'
        )
    ).order_by(ProcessedEmails.email_timestamp).first()
    
    if not processed_email:
        return None
    
    # Get full email content from RawEmail
    return get_email_metadata(db, processed_email.email_id)