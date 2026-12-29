"""
AI Model Loader and Inference Engine

Research Notes:
- Model: cardiffnlp/twitter-roberta-base-offensive
- Architecture: RoBERTa (Robustly Optimized BERT Pretraining Approach)
- Training: Fine-tuned on Twitter data for offensive language detection
- Why RoBERTa:
  * State-of-the-art performance on social media text
  * Handles informal language, slang, abbreviations
  * Pre-trained on large corpus, fine-tuned for offensive content
  * Lightweight enough to run on CPU
  * No external API dependency

- Inference: Single-pass classification (offensive vs not-offensive)
- Performance: ~100-200ms on CPU per message (acceptable for real-time chat)
"""

import torch
from transformers import AutoTokenizer, AutoModelForSequenceClassification
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class OffensiveLanguageDetector:
    """
    Singleton class for offensive language detection
    Loads model once at startup for efficiency
    """

    def __init__(self, model_name='cardiffnlp/twitter-roberta-base-offensive'):
        """
        Initialize model and tokenizer

        Args:
            model_name: HuggingFace model identifier
        """
        self.model_name = model_name
        self.device = torch.device('cpu')  # Force CPU for portability

        logger.info(f"🤖 Loading model: {model_name}")
        logger.info("⚙️  Using device: CPU")

        try:
            # Load tokenizer and model
            self.tokenizer = AutoTokenizer.from_pretrained(model_name)
            self.model = AutoModelForSequenceClassification.from_pretrained(model_name)

            # Move model to device and set to evaluation mode
            self.model.to(self.device)
            self.model.eval()

            # Get label mapping
            self.id2label = self.model.config.id2label

            logger.info("✅ Model loaded successfully")
            logger.info(f"📋 Labels: {self.id2label}")

        except Exception as e:
            logger.error(f"❌ Failed to load model: {e}")
            raise

    def predict(self, text):
        """
        Predict if text is offensive

        Args:
            text: Input text to classify

        Returns:
            dict: {
                'label': 'offensive' or 'not-offensive',
                'confidence': float (0-1),
                'is_offensive': bool
            }
        """
        if not text or not text.strip():
            return {
                'label': 'not-offensive',
                'confidence': 1.0,
                'is_offensive': False
            }

        try:
            # Tokenize input
            inputs = self.tokenizer(
                text,
                return_tensors='pt',
                truncation=True,
                max_length=512,
                padding=True
            ).to(self.device)

            # Run inference
            with torch.no_grad():
                outputs = self.model(**inputs)
                logits = outputs.logits

                # Get probabilities using softmax
                probabilities = torch.softmax(logits, dim=1)

                # Get prediction
                predicted_class = torch.argmax(probabilities, dim=1).item()
                confidence = probabilities[0][predicted_class].item()

                # Map to label
                label = self.id2label[predicted_class]

                # Determine if offensive
                # Model labels: {0: 'not-offensive', 1: 'offensive'}
                is_offensive = label.lower() in ['offensive', 'abuse', 'hate']

                result = {
                    'label': label,
                    'confidence': confidence,
                    'is_offensive': is_offensive
                }

                logger.info(f"🔍 Text: '{text[:50]}...' -> {label} ({confidence:.2f})")

                return result

        except Exception as e:
            logger.error(f"❌ Prediction error: {e}")
            # Fail-safe: return not-offensive on error
            return {
                'label': 'error',
                'confidence': 0.0,
                'is_offensive': False
            }

    def batch_predict(self, texts):
        """
        Predict multiple texts at once (for efficiency)

        Args:
            texts: List of strings

        Returns:
            list: List of prediction dicts
        """
        return [self.predict(text) for text in texts]


# Global model instance (loaded once at startup)
detector = None


def load_model(model_name='cardiffnlp/twitter-roberta-base-offensive'):
    """
    Load model globally (called once at app startup)
    """
    global detector
    if detector is None:
        detector = OffensiveLanguageDetector(model_name)
    return detector


def get_detector():
    """
    Get global detector instance
    """
    global detector
    if detector is None:
        raise RuntimeError("Model not loaded. Call load_model() first.")
    return detector
