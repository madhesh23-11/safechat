"""
Decision Engine for Context-Aware Cyberbullying Detection

Research Notes:
- Relationship-Aware Moderation: Different policies for friends vs strangers
- Why this approach:
  * Friends may use playful banter that appears offensive to ML models
  * Strangers have no established trust, require stricter moderation
  * Reduces false positives while maintaining protection

- Decision Matrix:
  ┌─────────────────┬─────────────┬─────────────────┐
  │ Offensive?      │ Relationship│ Action          │
  ├─────────────────┼─────────────┼─────────────────┤
  │ Yes             │ Stranger    │ BLOCK           │
  │ Yes             │ Friend      │ NUDGE (confirm) │
  │ No              │ Any         │ SAFE (deliver)  │
  └─────────────────┴─────────────┴─────────────────┘

- Real-Time Interception:
  * Messages are analyzed BEFORE delivery (not after)
  * Prevents harmful content from reaching recipient
  * Gives sender chance to reconsider (nudge mechanism)
"""

from dataclasses import dataclass
from enum import Enum
from typing import Optional
import logging

from database import db, Message, FlaggedMessage, is_friend
from model_loader import get_detector

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class ModerationAction(Enum):
    """Possible moderation outcomes"""
    SAFE = "safe"           # Message delivered immediately
    NUDGE = "nudged"        # Warning shown, sender confirms
    BLOCK = "blocked"       # Message blocked, not delivered


@dataclass
class ModerationResult:
    """
    Result of message moderation

    Attributes:
        action: The moderation action to take
        is_offensive: Whether AI detected offensive content
        confidence: AI confidence score (0-1)
        reason: Human-readable explanation
        requires_confirmation: Whether sender must confirm
    """
    action: ModerationAction
    is_offensive: bool
    confidence: float
    reason: str
    requires_confirmation: bool = False

    def to_dict(self):
        return {
            'action': self.action.value,
            'is_offensive': self.is_offensive,
            'confidence': round(self.confidence, 3),
            'reason': self.reason,
            'requires_confirmation': self.requires_confirmation
        }


class DecisionEngine:
    """
    Core decision-making engine for message moderation

    Implements the relationship-aware moderation policy:
    - Offensive + Stranger = Block
    - Offensive + Friend = Nudge
    - Not Offensive = Safe
    """

    def __init__(self):
        """Initialize with reference to AI detector"""
        self.detector = get_detector()
        logger.info("✅ Decision Engine initialized")

    def analyze_message(
        self,
        text: str,
        sender_id: int,
        receiver_id: int,
        language_mode: str = 'english'
    ) -> ModerationResult:
        """
        Analyze message and determine moderation action

        Args:
            text: Message content
            sender_id: ID of sender
            receiver_id: ID of receiver
            language_mode: 'english' or 'tanglish'

        Returns:
            ModerationResult with action and details
        """
        logger.info(f"📝 Analyzing message from {sender_id} to {receiver_id}")
        logger.info(f"📝 Language mode: {language_mode}")

        # Preprocess text if Tanglish
        processed_text = self._preprocess_tanglish(text) if language_mode == 'tanglish' else text

        # Get AI prediction
        prediction = self.detector.predict(processed_text)
        is_offensive = prediction['is_offensive']
        confidence = prediction['confidence']

        logger.info(f"🤖 AI Result: offensive={is_offensive}, confidence={confidence:.3f}")

        # If not offensive, immediately safe
        if not is_offensive:
            return ModerationResult(
                action=ModerationAction.SAFE,
                is_offensive=False,
                confidence=confidence,
                reason="Message content is appropriate",
                requires_confirmation=False
            )

        # Message is offensive - check relationship
        are_friends = is_friend(sender_id, receiver_id)
        logger.info(f"👥 Relationship: {'Friends' if are_friends else 'Strangers'}")

        if are_friends:
            # CASE 2: Offensive + Friend = Nudge
            return ModerationResult(
                action=ModerationAction.NUDGE,
                is_offensive=True,
                confidence=confidence,
                reason="This message may be hurtful. Are you sure you want to send it?",
                requires_confirmation=True
            )
        else:
            # CASE 1: Offensive + Stranger = Block
            return ModerationResult(
                action=ModerationAction.BLOCK,
                is_offensive=True,
                confidence=confidence,
                reason="Message blocked due to offensive content",
                requires_confirmation=False
            )

    def _preprocess_tanglish(self, text: str) -> str:
        """
        Preprocess Tanglish text for classification

        Research Notes:
        - Tanglish: Tamil written in English script (code-mixing)
        - Simple transliteration approach used
        - Model still performs reasonably on romanized text
        - Future work: dedicated Tanglish model

        Common Tanglish offensive terms are mapped to English equivalents
        for better model understanding.
        """
        # Basic Tanglish to English mapping for common offensive terms
        # This is a simplified approach - production would use proper transliteration
        tanglish_map = {
            # Common offensive words (Tanglish -> phonetic)
            'poda': 'go away',
            'podaa': 'go away',
            'podi': 'go away',
            'loosu': 'stupid fool',
            'mutta': 'idiot stupid',
            'muttaal': 'idiot fool',
            'kena': 'fool',
            'kenaa': 'fool',
            'naaye': 'dog insult',
            'naayi': 'dog insult',
            'otha': 'offensive curse',
            'thevdiya': 'offensive slur',
            'thevidiya': 'offensive slur',
            'sunni': 'offensive term',
            'baadu': 'offensive term',
            'poolee': 'offensive term',
            'mayiru': 'offensive curse',
            'mayir': 'offensive curse',
            'oombu': 'offensive verb',
            'vesam': 'disgusting',
            'koothi': 'offensive slur',
            'molai': 'inappropriate term',
            # Add more mappings as needed
        }

        processed = text.lower()
        for tanglish, english in tanglish_map.items():
            if tanglish in processed:
                processed = processed.replace(tanglish, english)

        return processed

    def record_message(
        self,
        sender_id: int,
        receiver_id: int,
        content: str,
        moderation_result: ModerationResult,
        language_mode: str = 'english',
        content_type: str = 'text',
        image_path: Optional[str] = None,
        delivered: bool = True
    ) -> Message:
        """
        Record message in database with moderation metadata

        Args:
            sender_id: ID of sender
            receiver_id: ID of receiver
            content: Message content
            moderation_result: Result from analyze_message
            language_mode: 'english' or 'tanglish'
            content_type: 'text' or 'image'
            image_path: Path to image if content_type is 'image'
            delivered: Whether message was delivered

        Returns:
            Created Message object
        """
        try:
            # Create message record
            message = Message(
                sender_id=sender_id,
                receiver_id=receiver_id,
                content=content,
                content_type=content_type,
                image_path=image_path,
                is_offensive=moderation_result.is_offensive,
                moderation_action=moderation_result.action.value,
                delivered=delivered,
                language_mode=language_mode
            )

            db.session.add(message)
            db.session.commit()

            # If offensive, create flagged message record
            if moderation_result.is_offensive:
                flagged = FlaggedMessage(
                    message_id=message.id,
                    reason='offensive_content',
                    action_taken=moderation_result.action.value
                )
                db.session.add(flagged)
                db.session.commit()

            logger.info(f"💾 Message recorded: ID={message.id}, action={moderation_result.action.value}")

            return message

        except Exception as e:
            db.session.rollback()
            logger.error(f"❌ Error recording message: {e}")
            raise

    def confirm_nudged_message(self, message_id: int) -> bool:
        """
        Confirm delivery of a nudged message (user clicked 'Send Anyway')

        Args:
            message_id: ID of the nudged message

        Returns:
            True if successful, False otherwise
        """
        try:
            message = Message.query.get(message_id)
            if message and message.moderation_action == 'nudged':
                message.delivered = True
                db.session.commit()
                logger.info(f"✅ Nudged message {message_id} confirmed and delivered")
                return True
            return False
        except Exception as e:
            db.session.rollback()
            logger.error(f"❌ Error confirming message: {e}")
            return False


# Global decision engine instance
engine = None


def init_decision_engine():
    """Initialize global decision engine (call after model is loaded)"""
    global engine
    if engine is None:
        engine = DecisionEngine()
    return engine


def get_decision_engine():
    """Get global decision engine instance"""
    global engine
    if engine is None:
        raise RuntimeError("Decision engine not initialized. Call init_decision_engine() first.")
    return engine
